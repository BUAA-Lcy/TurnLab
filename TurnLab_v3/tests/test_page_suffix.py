"""Check causal continuation, cache layout, gradients and the host-read boundary."""
from contextlib import ExitStack
from inspect import signature
import unittest
from unittest.mock import patch

torch = None
try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint, page_eval, page_task, page_train
    from turnlab.resume import ATOL, RTOL, VOCAB, Decoder
    try:
        import torch
    except ImportError:
        pass


@unittest.skipUnless(np is not None, "导入模型模块需要 NumPy")
class ForwardAPI(unittest.TestCase):
    def test_original_signature_and_optional_prefix(self):
        self.assertEqual(str(signature(page_train.forward)), "(weights, ids)")
        self.assertEqual(str(signature(page_train.forward_suffix)), "(weights, ids, prefix=None)")


@unittest.skipUnless(torch is not None, "增量前向计算需要 NumPy 和 PyTorch")
class ForwardSuffixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)

    def setUp(self):
        self.ids = torch.tensor([[0, 63, 12, 8, 9, 6, 1], [0, 63, 12, 8, 4, 3, 5]])
        self.w = {k: torch.tensor(v, requires_grad=True)
                  for k, v in checkpoint.arrays(Decoder(7)).items()}

    def test_every_split_including_one_new_token(self):
        logits, k, v = page_train.forward(self.w, self.ids)
        for r in range(self.ids.shape[1]):
            # Slicing leaves a non-contiguous view of the old positions.
            prefix = (k[:, :, :, :r], v[:, :, :, :r]) if r else None
            actual = page_train.forward_suffix(self.w, self.ids[:, r:], prefix)
            with self.subTest(r=r):
                for got, expected in zip(actual, (logits[:, r:], k, v), strict=True):
                    torch.testing.assert_close(got, expected, atol=ATOL, rtol=RTOL)
                if prefix:
                    for old, new in zip(prefix, actual[1:], strict=True):
                        self.assertTrue(torch.equal(old, new[:, :, :, :r]))

    def test_two_greedy_steps_on_held_out_prompts(self):
        model = checkpoint.load(checkpoint.BUNDLED)
        weights = {k: torch.tensor(v) for k, v in checkpoint.arrays(model).items()}
        questions = page_task.cases('test')
        expected = page_eval.reference(model, questions)
        ids = torch.tensor([page_task.prompt(*pair) for pair in questions])
        for r in (0, 2, 4):
            parts, prefix = [], None
            if r:
                scores, k, v = page_train.forward_suffix(weights, ids[:, :r])
                prefix = (k, v)
                parts.append(scores)
            scores, k, v = page_train.forward_suffix(weights, ids[:, r:], prefix)
            parts.append(scores)
            for _ in range(2):
                token = scores[:, -1].argmax(dim=-1, keepdim=True)
                scores, k, v = page_train.forward_suffix(weights, token, (k, v))
                parts.append(scores)
            # [batch, layers, Hkv, positions, D] → one row per position.
            rows = [torch.cat(parts, 1), *(t.permute(0, 3, 1, 2, 4).flatten(2) for t in (k, v))]
            actual = torch.cat(rows, 2).numpy()
            with self.subTest(r=r):
                np.testing.assert_allclose(actual, expected, atol=ATOL, rtol=RTOL, equal_nan=False)
                np.testing.assert_array_equal(actual[:, 4:, :VOCAB].argmax(-1),
                                              expected[:, 4:, :VOCAB].argmax(-1))

    def test_loss_on_new_positions_still_reaches_the_prefix(self):
        scores, _, _ = page_train.forward(self.w, self.ids)
        full = torch.autograd.grad(scores[:, 4:].square().mean(), tuple(self.w.values()))
        _, k, v = page_train.forward_suffix(self.w, self.ids[:, :4])
        suffix, _, _ = page_train.forward_suffix(self.w, self.ids[:, 4:], (k, v))
        split = torch.autograd.grad(suffix.square().mean(), tuple(self.w.values()))
        for key, got, expected in zip(self.w, split, full, strict=True):
            with self.subTest(weight=key):
                torch.testing.assert_close(got, expected, atol=ATOL, rtol=RTOL)
        # Token 63 occurs only in the prefix.
        self.assertGreater(dict(zip(self.w, split))["embedding"][63].abs().sum().item(), 0)

    def test_fast_path_no_host_reads_and_public_range_check(self):
        with ExitStack() as stack:
            for name in ("item", "tolist", "cpu", "numpy"):
                stack.enter_context(patch.object(torch.Tensor, name, side_effect=AssertionError(name)))
            _, k, v = page_train.forward_suffix(self.w, self.ids[:, :2])
            page_train.forward_suffix(self.w, self.ids[:, 2:], (k, v))
        for bad in (-1, VOCAB):
            with self.assertRaises(ValueError):
                page_train.forward(self.w, torch.tensor([[bad]]))

    def test_reject_bad_layouts_before_indexing(self):
        for bad in (None, self.ids.float(), self.ids[0], self.ids[:, :0], self.ids[:0]):
            with self.assertRaises(ValueError):
                page_train.forward_suffix(self.w, bad)
        _, k, v = page_train.forward(self.w, self.ids[:, :4])
        for bad in ((), (k,), (k, v, v), (None, v), (k, v.double()),
                    (k, torch.empty_like(v, device='meta')), (k, v[..., :3, :]),
                    (k[..., :0, :], v[..., :0, :]), (k[:1], v[:1]), (k[:, :1], v[:, :1]),
                    (k[:, :, :1], v[:, :, :1]), (k[..., :4], v[..., :4]), (k[0], v[0])):
            with self.assertRaises(ValueError):
                page_train.forward_suffix(self.w, self.ids[:, 4:], bad)


if __name__ == '__main__':
    unittest.main()
