"""Optional PyTorch path. These tests never depend on a stored checkpoint."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

torch = None
try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint, page_task, page_train
    from turnlab.resume import ATOL, RTOL, Decoder
    try:
        import torch
    except ImportError:
        pass


@unittest.skipUnless(np is not None, "Checking the training module requires NumPy")
class TrainingModule(unittest.TestCase):
    def test_optional_import(self):
        code = "from turnlab import page_train; import sys; assert 'torch' not in sys.modules"
        subprocess.run([sys.executable, "-B", "-c", code],
                       cwd=Path(__file__).resolve().parents[1], check=True)


@unittest.skipUnless(torch is not None, "Installing PyTorch enables the training checks")
class TrainingChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        before = torch.get_num_threads()
        cls.addClassCleanup(torch.set_num_threads, before)
        torch.set_num_threads(1)

    def setUp(self):
        self.model = Decoder(7)
        self.weights = {key: torch.tensor(value, requires_grad=True)
                        for key, value in checkpoint.arrays(self.model).items()}

    def test_all_logits_and_layers_including_identical_prefixes(self):
        ids = torch.tensor([[0, 63, 14, 8, 9, 6, 1], [0, 63, 14, 8, 0, 3, 0]])
        results = page_train.forward(self.weights, ids)
        logits, keys, values = [x.detach().numpy() for x in results]
        self.assertEqual(logits.shape, (2, 7, 64))
        self.assertEqual(keys.shape, (2, 2, 2, 7, 8))
        for i, row in enumerate(ids.tolist()):
            refs = [self.model.full(row[:n]) for n in range(1, len(row)+1)]
            for got, want in ((logits[i], np.stack([ref.logits for ref in refs])),
                              (keys[i], refs[-1].k), (values[i], refs[-1].v)):
                np.testing.assert_allclose(got, want, atol=ATOL, rtol=RTOL)
        np.testing.assert_array_equal(logits[0, :4], logits[1, :4])

    def test_split_alignment_loss_and_gradients(self):
        pairs, questions, labels = page_train.training_data("cpu")
        self.assertEqual(len(set(pairs)), 192)
        self.assertTrue(all((i + 3*p) % 7 != 0 for p, i in pairs))
        self.assertEqual(questions.tolist(), [[32, p, 33, i, 34] for p, i in pairs])
        self.assertEqual(labels.tolist(), [[i//p, i%p, 35] for p, i in pairs])
        examples = slice(0, 192, 27)
        loss = page_train.answer_loss(self.weights, questions[examples], labels[examples])
        losses = []
        for row, gold in zip(questions[examples].tolist(), labels[examples].tolist(), strict=True):
            for token in gold:
                scores = self.model.full(row).logits.astype(np.float64)
                losses.append(np.logaddexp.reduce(scores) - scores[token])
                row.append(token)
        self.assertAlmostEqual(loss.item(), np.mean(losses), places=5)
        loss.backward()
        for name, x in self.weights.items():
            with self.subTest(weight=name):
                self.assertTrue(torch.isfinite(x.grad).all().item())
                self.assertGreater(torch.count_nonzero(x.grad).item(), 0)
        with patch.object(page_task, "cases", return_value=[(2, 1)]):
            with self.assertRaises(ValueError):
                page_train.training_data("cpu")

    def test_three_greedy_steps_and_rejected_tokens(self):
        questions = torch.tensor([[32, 5, 33, 0, 34], [32, 2, 33, 27, 34]])
        result = page_train.greedy(self.weights, questions, 3)
        for row, guesses in zip(questions.tolist(), result.tolist(), strict=True):
            for guess in guesses:
                self.assertEqual(guess, int(self.model.full(row).logits.argmax()))
                row.append(guess)
        for bad in (None, torch.tensor([2]), torch.tensor([[-1]]), torch.tensor([[64]]),
                    torch.empty(3, 0, dtype=torch.long), torch.tensor([[2.0]])):
            with self.assertRaises(ValueError):
                page_train.forward(self.weights, bad)

    def test_training_roundtrip_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "out"
            with patch.object(page_train, "STEPS", 2), patch.object(page_train, "OBSERVE", (0, 2)):
                page_train.train(path)
            model = path / "model.npz"
            record = json.loads((path / "training.json").read_text())
            self.assertEqual(record["sha256"], hashlib.sha256(model.read_bytes()).hexdigest())
            self.assertEqual(record["train_pairs"], [list(p) for p in page_task.cases("train")])
            self.assertEqual(record["loss_rows"], [4, 5, 6])
            a, b = record["curve"]
            self.assertEqual((a["step"], b["step"]), (0, 2))
            self.assertGreater(a["train_loss"], b["train_loss"])
            trained = checkpoint.load(model, expected_sha256=record["sha256"])
            self.assertFalse(np.array_equal(self.model.output, trained.output))
            with self.assertRaises(FileExistsError):
                page_train.train(path)
            with self.assertRaises(ValueError):
                page_train.train(path / "other", "unknown")
            self.assertFalse((path / "other").exists())


if __name__ == "__main__":
    unittest.main()
