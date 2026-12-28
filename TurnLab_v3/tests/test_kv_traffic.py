"""Trace logical indices in _paged_gqa with NumPy.

The test executes the Python expressions, not a device compiler. It measures
neither CUDA transactions nor bandwidth and makes no cache-hit assumptions.
"""
import importlib.util
from itertools import product
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from turnlab.kv_traffic import account, check_layout

try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import attention


class Pointer:
    """Keep the actual offsets of each load or store, including repeated addresses."""
    def __init__(self, data, offset=0, calls=None, writable=False):
        self.data, self.offset = data, np.asarray(offset)
        self.calls = [] if calls is None else calls
        self.writable = writable

    def __add__(self, delta):
        return Pointer(self.data, self.offset + delta, self.calls, self.writable)

    def record(self, writing, mask=True):
        active = np.broadcast_to(mask, self.offset.shape)
        offsets = self.offset[active]
        if self.writable != writing or (offsets < 0).any() or (offsets >= self.data.size).any():
            raise AssertionError('wrong buffer direction or out-of-bounds access')
        self.calls.append(offsets)
        return active, offsets

    @property
    def indices(self):
        return np.concatenate(self.calls)


def load(ptr, mask=True, other=0):
    active, offsets = ptr.record(False, mask)
    values = np.full(ptr.offset.shape, other, dtype=ptr.data.dtype)
    values[active] = ptr.data.ravel()[offsets]
    # TABLE returns a scalar. Q/K/V are converted to FP32 by .to(tl.float32).
    return values[()] if not values.ndim else SimpleNamespace(to=values.astype)


def store(ptr, values):
    _, offsets = ptr.record(True)
    if values.dtype != np.float32:
        raise AssertionError('expected an FP32 accumulator')
    ptr.data.ravel()[offsets] = values


def source_kernel():
    """Only the module import sees the stand-ins. Avoid importing a real GPU stack."""
    tl = ModuleType('triton.language')
    tl.constexpr, tl.float32 = int, np.float32
    tl.arange, tl.full, tl.range = np.arange, np.full, range
    tl.cdiv = lambda n, size: (n+size-1)//size
    tl.load, tl.store = load, store
    tl.sum, tl.exp, tl.maximum, tl.max = np.sum, np.exp, np.maximum, np.max
    tl.where = lambda mask, x, y: np.where(mask, x, y).astype(x.dtype, copy=False)
    triton = ModuleType('triton')
    triton.language, triton.jit = tl, lambda fn: fn
    source = Path(attention.__file__).with_name('gpu_attention.py')
    spec = importlib.util.spec_from_file_location('turnlab._test_paged_gqa', source)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'triton': triton, 'triton.language': tl, 'torch': ModuleType('torch')}):
        spec.loader.exec_module(module)
    return module._paged_gqa, tl


class Traffic(unittest.TestCase):
    def test_empty_slots_and_page_step(self):
        a, b, c = (account(length=n) for n in (511, 512, 513))
        self.assertEqual([x['tail'] for x in (a, b, c)], [1, 0, 31])
        self.assertEqual(a['allocated_bytes'], b['allocated_bytes'])
        self.assertEqual(c['allocated_bytes'] - b['allocated_bytes'], 16_384)
        self.assertEqual(b['requests'] - a['requests'], 2048)
        self.assertEqual(c['requests'] - b['requests'], 2048 + 8*4)
        self.assertEqual(c['once'] - b['once'], 512 + 4)
        self.assertEqual((c['requests'], c['once'], c['work']), (1_054_240, 265_796, 1_050_624))

    def test_invalid_shapes(self):
        for key, bad in product(('length', 'heads', 'kv_heads', 'dim', 'page'), (0, -1, True, 2., '2', None)):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                account(**{key: bad})
        for heads, kv_heads in ((7, 2), (4, 8)):
            with self.assertRaises(ValueError):
                account(heads=heads, kv_heads=kv_heads)

    @unittest.skipUnless(np is not None, 'NumPy is needed for physical pages')
    def test_twelve_fp16_layouts(self):
        for length, kv_heads in product((511, 512, 513), (1, 2, 4, 8)):
            with self.subTest(length=length, kv_heads=kv_heads):
                counts = account(length=length, kv_heads=kv_heads)
                result = check_layout(counts)
                _, k, v = attention.inputs(length=length, kv_heads=kv_heads)
                staging = attention.PagedKV.pack(k, v)
                self.assertEqual(staging.k.dtype, np.float32)
                self.assertEqual(counts['allocated_bytes']*2, staging.k.nbytes + staging.v.nbytes)
                self.assertEqual(counts['valid_bytes']*2, k.nbytes + v.nbytes)
                self.assertEqual(result['last_physical_page'], staging.table[-1])
                self.assertEqual(result['checked'], 512)
                self.assertLessEqual(result['max_abs'], attention.ATOL)
        bad = account()
        bad['allocated_bytes'] *= 2  # incorrectly report the FP32 staging buffer
        with self.assertRaises(AssertionError):
            check_layout(bad)

    @unittest.skipUnless(np is not None, 'NumPy is needed for source-level tracing')
    def test_all_programs_with_masked_loads(self):
        watched = ('torch', 'triton', 'triton.language', 'turnlab.gpu_attention', 'turnlab._test_paged_gqa')
        absent = object()
        before = {name: sys.modules.get(name, absent) for name in watched}
        kernel, tl = source_kernel()
        for name in watched:
            self.assertIs(sys.modules.get(name, absent), before[name])
        shapes = [(n, 8, 2, 64, 32) for n in (511, 512, 513)]
        shapes += [(35, 6, 2, 32, 16), (1, 4, 1, 128, 64), (65, 4, 4, 128, 64)]
        for shape in shapes:
            with self.subTest(shape=shape):
                self.trace(kernel, tl, *shape)

    def trace(self, kernel, tl, length, heads, kv_heads, dim, page):
        q, k, v = (x.astype(np.float16) for x in attention.inputs(length, heads, kv_heads, dim))
        cache = attention.PagedKV.pack(k, v, page, shuffle=True)
        query = Pointer(q)
        keys, values = (Pointer(x.astype(np.float16)) for x in (cache.k, cache.v))
        table = Pointer(cache.table)
        out = Pointer(np.full(q.shape, np.nan, dtype=np.float32), writable=True)
        group = heads // kv_heads
        for h in range(heads):
            tl.program_id = lambda axis, h=h: (h,)[axis]
            kernel(query, keys, values, table, out, length, np.float32(dim**-.5),
                   HKV=kv_heads, GROUP=group, PAGE=page, D=dim)
        np.testing.assert_allclose(out.data, attention.reference(q, k, v),
                                   atol=attention.ATOL, rtol=attention.RTOL)
        np.testing.assert_array_equal(query.indices, np.arange(q.size))
        np.testing.assert_array_equal(out.indices, np.arange(q.size))
        np.testing.assert_array_equal(table.indices, np.tile(np.arange(cache.table.size), heads))

        # Index the physical array as a tensor, independently of the kernel's
        # flattening formula. A joint K/V permutation may preserve the answer.
        physical = np.arange(keys.data.size).reshape(keys.data.shape)
        logical = physical[cache.table].transpose(1, 0, 2, 3).reshape(kv_heads, -1, dim)
        expected = np.repeat(logical[:, :length], group, axis=0).ravel()
        for buf in (keys, values):
            np.testing.assert_array_equal(buf.indices, expected)
            visits = np.bincount(buf.indices, minlength=buf.data.size).reshape(buf.data.shape)
            np.testing.assert_array_equal(visits, np.isfinite(buf.data)*group)

        buffers = (query, keys, values, table, out)
        requested = [buf.indices.size * buf.data.itemsize for buf in buffers]
        unique = [np.unique(buf.indices).size * buf.data.itemsize for buf in buffers]
        observed = dict(pages=table.data.size, tail=np.isnan(keys.data[:, 0, :, 0]).sum(),
                        group=visits.max(), valid_bytes=unique[1]+unique[2],
                        allocated_bytes=keys.data.nbytes + values.data.nbytes,
                        query_bytes=requested[0], kv_requests=requested[1]+requested[2],
                        table_bytes=unique[3], table_requests=requested[3], output_bytes=requested[4],
                        requests=sum(requested), once=sum(unique),
                        work=2*(keys.indices.size + values.indices.size))
        predicted = account(length, heads, kv_heads, dim, page)
        self.assertEqual(observed, {key: predicted[key] for key in observed})


if __name__ == '__main__':
    unittest.main()
