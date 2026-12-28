"""按进程核对分片、通信输入和续算结果。用整模型提供另一进程的值，不启动进程组。"""
from contextlib import ExitStack
import unittest
from unittest.mock import patch

from turnlab import tp

torch = None
try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint, page_train, tp_model
    from turnlab.resume import ATOL, RTOL, Decoder
    try:
        import torch
        import torch.distributed as dist
    except ImportError:
        torch = None


@unittest.skipUnless(np is not None, "检查权重清单需要 NumPy")
class LayoutTests(unittest.TestCase):
    def test_local_and_replicated_weights(self):
        for mode in ("gather", "reduce"):
            count = 0
            for name, axis, shape in tp_model._layout(mode):
                key = name.split(".")[-1]
                full = checkpoint.SHAPES[name]
                if key in ("embedding", "output") or (mode == "gather" and key in ("wo", "down")):
                    self.assertIsNone(axis)
                    self.assertEqual(shape, full)
                elif key in ("wo", "down"):
                    self.assertEqual((axis, shape), (0, (full[0] // 2, full[1])))
                else:
                    self.assertEqual((axis, shape), (1, (full[0], full[1] // 2)))
                count += shape[0] * shape[1]
            self.assertEqual(count, tp.parameter_count(mode))


@unittest.skipUnless(torch is not None, "检查本地张量需要 NumPy 和 PyTorch")
class ShardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)

    def setUp(self):
        self.arrays = checkpoint.arrays(Decoder(7))
        self.ids = torch.tensor([[0, 63, 12, 8, 9, 6, 1], [0, 63, 12, 8, 4, 3, 5]])

    def test_slices_reassemble_without_retaining_full_storage(self):
        for mode in ("gather", "reduce"):
            left, right = (tp_model.shard(self.arrays, rank, mode, "cpu") for rank in (0, 1))
            for name, axis, shape in tp_model._layout(mode):
                for tensor in (left[name], right[name]):
                    self.assertEqual(tensor.shape, shape)
                    self.assertEqual(tensor.untyped_storage().nbytes(), tensor.numel() * 4)
                    self.assertFalse(np.shares_memory(tensor.numpy(), self.arrays[name]))
                if axis is None:
                    self.assertTrue(torch.equal(left[name], right[name]))
                    whole = left[name]
                else:
                    whole = torch.cat((left[name], right[name]), dim=axis)
                np.testing.assert_array_equal(whole.numpy(), self.arrays[name])

    def test_invalid_rank_mode_device_and_weights(self):
        for rank in (-1, 2, False, 1.0):
            with self.assertRaises(ValueError):
                tp_model.shard(self.arrays, rank, "reduce", "cpu")
        for mode, device in (("sum", "cpu"), ("gather", "meta")):
            with self.assertRaises(ValueError):
                tp_model.shard(self.arrays, 0, mode, device)
        with self.assertRaises(ValueError):
            tp_model.shard(self.arrays | {"embedding": self.arrays["embedding"][:1]},
                           0, "reduce", "cpu")

    def test_reject_bad_inputs_before_communication(self):
        weights = tp_model.shard(self.arrays, 0, "reduce", "cpu")
        for ids in (self.ids.float(), self.ids[0], self.ids[:0], torch.tensor([[-1, 64]])):
            with self.assertRaises(ValueError):
                tp_model.forward(weights, ids, "reduce")
        for bad in (weights["output"].double(), weights["output"][:1], None):
            with self.assertRaises(ValueError):
                tp_model.forward(weights | {"output": bad}, self.ids, "reduce")
        with self.assertRaises(ValueError):
            tp_model.forward(weights, self.ids, "gather")
        with patch.object(dist, "is_available", return_value=False), self.assertRaises(RuntimeError):
            tp_model.forward(weights, self.ids, "reduce")

    @unittest.skipUnless(torch is not None and dist.is_available(), "需要 torch.distributed 接口")
    def test_wrong_world_size_and_nonlocal_prefix(self):
        weights = tp_model.shard(self.arrays, 1, "gather", "cpu")
        with patch.object(dist, "is_initialized", return_value=True):
            with patch.object(dist, "get_world_size", return_value=1), self.assertRaises(RuntimeError):
                tp_model.forward(weights, self.ids, "gather")
            full = torch.zeros(2, 2, 2, 1, 8)
            with patch.object(dist, "get_world_size", return_value=2), self.assertRaises(ValueError):
                tp_model.forward(weights, self.ids, "gather", (full, full))

    @unittest.skipUnless(torch is not None and dist.is_available(), "需要 torch.distributed 接口")
    def test_both_ranks_each_projection_and_incremental_kv(self):
        full = {key: torch.tensor(v) for key, v in self.arrays.items()}
        # 保存整模型每次投影的输入。乘法结果由整模型直接计算，不拼接分片。
        inputs = {}

        def project(layer, site, hidden, weight):
            inputs[layer, site] = hidden, weight
            return hidden @ weight

        logits, k, v = page_train._forward_suffix(full, self.ids, None, project=project)
        for mode in ("gather", "reduce"):
            for rank in (0, 1):
                shard = tp_model.shard(self.arrays, rank, mode, "cpu")
                prefix = None
                for start, end in ((0, 5), (5, 6), (6, 7)):
                    with self.subTest(mode=mode, rank=rank, start=start):
                        out = self._step(shard, rank, mode, start, end, prefix, inputs)
                        expected = (logits[:, start:end], k[:, :, rank:rank+1, :end],
                                    v[:, :, rank:rank+1, :end])
                        for got, want in zip(out, expected, strict=True):
                            torch.testing.assert_close(got, want, atol=ATOL, rtol=RTOL)
                        prefix = out[1:]

    def _step(self, shard, rank, mode, start, end, prefix, inputs):
        events, remote = [], []

        def trace(layer, site, tensor):
            events.append((layer, site))
            hidden, weight = inputs[layer, site]
            pieces = hidden[:, start:end].chunk(2, dim=-1)
            if mode == "reduce":
                pieces = [x @ w for x, w in zip(pieces, weight.chunk(2, dim=0))]
            torch.testing.assert_close(tensor, pieces[rank], atol=ATOL, rtol=RTOL)
            remote.append(pieces[1-rank])

        def gather(outputs, local):
            self.assertEqual(mode, "gather")
            outputs[rank].copy_(local)
            outputs[1-rank].copy_(remote.pop())

        def reduce(local, op):
            self.assertEqual((mode, op), ("reduce", dist.ReduceOp.SUM))
            local.add_(remote.pop())

        with ExitStack() as stack:
            for name, replacement in (("is_initialized", lambda: True), ("get_world_size", lambda: 2),
                                      ("all_gather", gather), ("all_reduce", reduce)):
                stack.enter_context(patch.object(dist, name, replacement))
            out = tp_model.forward(shard, self.ids[:, start:end], mode, prefix, trace)
        self.assertEqual(events, [(0, "attn"), (0, "ffn"), (1, "attn"), (1, "ffn")])
        self.assertFalse(remote)
        return out


if __name__ == "__main__":
    unittest.main()
