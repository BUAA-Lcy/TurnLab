"""A continuous batch of new decoder rows, with caller-supplied physical pages.

Only constructing BatchModel requires NumPy. The caller owns allocation,
reference counts, cancellation and the association of page tables with histories.
The model accepts shared read-only pages. Copy a shared partial page before
appending to it. Verification uses a separate, deliberately expensive full pass.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


@dataclass(frozen=True)
class _Request:
    name: str
    rows: slice          # Intervals in the combined batch of NEW rows
    start: int           # Number of previously computed positions
    slots: np.ndarray    # Token order -> physical slot, including the old prefix
    history: tuple[int, ...] | None


class BatchModel:
    """FP32 two-layer decoder. One instance represents one physical KV pool."""

    def __init__(self, pages: int, page: int, seed=7, *, verify=False, decoder=None):
        if any(type(n) is not int or n < 1 for n in (pages, page)):
            raise ValueError('页数和每页槽数须为正整数')
        if type(seed) is not int or seed < 0 or type(verify) is not bool:
            raise ValueError('seed 须为非负整数，verify 须为布尔值')
        import numpy as np
        from .resume import Decoder, D, HKV, LAYERS

        self.pages, self.page, self.verify = pages, page, verify
        if decoder is not None and not isinstance(decoder, Decoder):
            raise ValueError('请传入与本课形状匹配的 Decoder')
        self.model = Decoder(seed) if decoder is None else decoder
        # Concatenate the fixed weights once. One row of X @ W contains Q, K and V.
        self._qkv = tuple(np.concatenate(weights[:3], axis=1) for weights in self.model.weights)
        self._cache = np.full((pages, page, LAYERS, 2, HKV, D), np.nan, dtype=np.float32)
        self._flat = self._cache.reshape(pages*page, LAYERS, 2, HKV, D)  # view, not a second pool
        self._state = [(None, 0)]*pages  # (logical page number, initialized slots)
        self.stats = dict(steps=0, rows=0, predictions=0, checked_rows=0, logits=0,
                          max_logits_error=0., max_kv_error=0., copied_pages=0, copied_slots=0,
                          projection_batches=0, max_batch_rows=0, max_requests=0,
                          allocated_bytes=self._cache.nbytes, page_bytes=self._cache[0].nbytes)

    def _page_id(self, number):
        return type(number) is int and 0 <= number < self.pages

    def _set_extent(self, physical, logical, valid):
        # A recycled page may still contain a longer suffix from a cancelled job.
        self._cache[physical, valid:] = float('nan')
        self._state[physical] = (logical, valid)

    def copy_page(self, source: int, target: int, valid: int):
        """The caller supplies a free destination. Copy both layers and both K/V planes."""
        if not self._page_id(source) or not self._page_id(target) or source == target:
            raise ValueError('复制需要两个不同的有效物理页号')
        logical, filled = self._state[source]
        if type(valid) is not int or not 1 <= valid <= filled:
            raise ValueError('复制长度须为正且不能超出源页已写入的范围')
        self._cache[target, :valid] = self._cache[source, :valid]
        self._set_extent(target, logical, valid)
        self.stats['copied_pages'] += 1
        self.stats['copied_slots'] += valid

    def _prepare(self, work):
        """Check the whole step against the pre-step page state, before writing anything."""
        import numpy as np
        from .resume import VOCAB

        def tokens_ok(seq):
            return isinstance(seq, tuple) and seq and all(type(t) is int and 0 <= t < VOCAB for t in seq)

        if not isinstance(work, list) or not work:
            raise ValueError('每步须有至少一个请求')
        names, used, writes = set(), set(), {}
        requests, inputs, positions = [], [], []
        for entry in work:
            if not isinstance(entry, dict):
                raise ValueError('每个请求须为字典')
            name, start = entry.get('name'), entry.get('start')
            tokens, table = entry.get('tokens'), entry.get('table')
            if not isinstance(name, str) or not name.strip() or name in names:
                raise ValueError('每步的请求名须非空且互不相同')
            names.add(name)
            if type(start) is not int or start < 0 or not tokens_ok(tokens):
                raise ValueError(f'{name} 的起始位置或新增词元不合法')
            end = start + len(tokens)
            history = entry.get('history') if self.verify else None
            if self.verify and (not tokens_ok(history) or len(history) != end or history[start:] != tokens):
                raise ValueError(f'{name} 的 history 须包含旧前缀和本步全部新增词元')
            if (not isinstance(table, tuple) or len(table) != (end+self.page-1)//self.page
                    or not all(self._page_id(p) for p in table) or len(set(table)) != len(table)):
                raise ValueError(f'{name} 的页表长度、页号或唯一性不符')
            for logical, physical in enumerate(table):
                first = logical * self.page
                old = min(self.page, max(0, start-first))
                new = min(self.page, end-first)
                if physical in writes or (new > old and physical in used):
                    raise ValueError(f'物理页 {physical} 在同一批内被共享并写入，请先复制')
                index, filled = self._state[physical]
                if old and (index != logical or filled < old):
                    raise ValueError(f'{name} 的旧页 {physical} 位置不符或有效槽不足')
                used.add(physical)
                if new > old:
                    writes[physical] = (logical, new)
            pos = np.arange(end, dtype=np.intp)
            slots = np.asarray(table)[pos // self.page] * self.page + pos % self.page
            rows = slice(len(inputs), len(inputs)+len(tokens))
            requests.append(_Request(name, rows, start, slots, history))
            inputs.extend(tokens)
            positions.extend(range(start, end))
        return requests, inputs, positions, writes

    def _forward(self, requests, inputs, positions):
        """Fuse projections across requests, but keep each attention problem separate."""
        import numpy as np
        from . import prefill
        from .resume import D, HKV, HQ, LAYERS, WIDTH

        def norm(x):
            return x / np.sqrt(np.mean(x*x, axis=1, keepdims=True) + np.float32(1e-6))

        # Adjacent rows in the batch need not be neighbors in any sequence.
        angle = np.asarray(positions, dtype=np.float32)[:, None, None] * self.model.freq
        cos, sin = np.cos(angle), np.sin(angle)

        def rotate(x):
            y = np.empty_like(x)
            even, odd = x[:, :, ::2], x[:, :, 1::2]
            y[:, :, ::2] = even*cos - odd*sin
            y[:, :, 1::2] = even*sin + odd*cos
            return y

        size = len(inputs)
        x = self.model.embedding[inputs]
        pending = np.empty((size, LAYERS, 2, HKV, D), dtype=np.float32)
        for layer, (_, _, _, wo, up, down) in enumerate(self.model.weights):
            projection = np.matmul(norm(x), self._qkv[layer])
            q, k, v = np.split(projection, (WIDTH, WIDTH+HKV*D), axis=1)
            q = rotate(q.reshape(size, HQ, D))
            pending[:, layer, 0] = rotate(k.reshape(size, HKV, D))
            pending[:, layer, 1] = v.reshape(size, HKV, D)
            context = np.empty_like(x)
            for r in requests:
                # Gather the paged prefix only for this request and this layer.
                # No old row is projected. The final page may be only partly valid.
                kv = pending[r.rows, layer]
                if r.start:
                    old = self._flat[r.slots[:r.start], layer]
                    kv = np.concatenate((old, kv), axis=0)
                keys, values = kv.transpose(1, 2, 0, 3)
                y = prefill.tiled(q[r.rows].transpose(1, 0, 2), keys, values,
                                  prefix=r.start, rows=16, cols=self.page)
                context[r.rows] = y.transpose(1, 0, 2).reshape(-1, WIDTH)
            x = x + context @ wo
            x = x + np.maximum(norm(x) @ up, 0) @ down
        return pending, norm(x) @ self.model.output

    def _check(self, r, pending, logits, prediction):
        """The independent oracle uses no page table and recomputes only for testing."""
        import numpy as np
        from .resume import ATOL, RTOL

        def compare(got, expected, label):
            np.testing.assert_allclose(got, expected, atol=ATOL, rtol=RTOL, equal_nan=False,
                                       err_msg=f'{r.name} {label}')
            return float(np.max(np.abs(got-expected)))

        trace = self.model.full(r.history)
        kv = np.concatenate((self._flat[r.slots[:r.start]], pending[r.rows]), axis=0)
        keys, values = kv.transpose(2, 1, 3, 0, 4)
        kv_error = max(compare(keys, trace.k, 'K'), compare(values, trace.v, 'V'))
        # Decoder.full returns every position's KV but only the last logits.
        targets = [self.model.full(r.history[:end]).logits for end in range(r.start+1, len(r.history))]
        logits_error = compare(logits[r.rows], np.stack(targets + [trace.logits]), 'logits')
        if prediction != int(np.argmax(trace.logits)):
            raise AssertionError(f'{r.name} 末位贪心输出不一致')
        return kv_error, logits_error

    def step(self, work: list[dict]) -> dict[str, int]:
        """Consume new token tuples, then return one greedy prediction per request.

        Entries have name, start, tokens and table. With verify=True also supply
        history through the end of this step. Predictions are *not* cached until
        the caller supplies them as inputs in a subsequent step.
        """
        import numpy as np

        requests, inputs, positions, writes = self._prepare(work)
        pending, logits = self._forward(requests, inputs, positions)
        answers = {r.name: int(np.argmax(logits[r.rows.stop-1])) for r in requests}
        stats = self.stats
        if self.verify:
            errors = [self._check(r, pending, logits, answers[r.name]) for r in requests]
            stats['max_kv_error'] = max(stats['max_kv_error'], max(kv for kv, _ in errors))
            stats['max_logits_error'] = max(stats['max_logits_error'], max(y for _, y in errors))
            stats['checked_rows'] += len(inputs)
            stats['logits'] += logits.size

        # Publish after all requests have passed. A failed check cannot corrupt
        # a shared prefix, or leave only the first layer of a new page initialized.
        for r in requests:
            self._flat[r.slots[r.start:]] = pending[r.rows]
        for physical, (logical, filled) in writes.items():
            self._set_extent(physical, logical, filled)
        stats['steps'] += 1
        stats['rows'] += len(inputs)
        stats['predictions'] += len(requests)
        stats['projection_batches'] += len(self._qkv)
        stats['max_batch_rows'] = max(stats['max_batch_rows'], len(inputs))
        stats['max_requests'] = max(stats['max_requests'], len(requests))
        return answers
