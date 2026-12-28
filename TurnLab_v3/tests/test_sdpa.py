"""Read the archived SDPA outputs without PyTorch or access to either device."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from turnlab import sdpa


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
METHODS = ("square", "offset", "upper_left")
BOOK = np.array([[2, 4, 1, -2], [4, 4/3, 5/3, 2], [5, 9/4, 2, 7/4],
                 [205/3, 3/4, 14/3, 23/12]])


def archive(device):
    return json.loads((EXAMPLES / f"sdpa-{device}.json").read_text(encoding="utf8"))


def masked_product(inputs, prefix, shift):
    # Keep the same suffix queries for both masks, even when the queries differ.
    q, k, v = (x.astype(np.float64) for x in inputs)
    scores = q[:, prefix:] @ k.swapaxes(-1, -2) / np.sqrt(q.shape[-1])
    i, j = np.indices(scores.shape[-2:])
    scores[:, j > i + shift] = -np.inf
    weights = np.exp(scores - scores.max(axis=-1, keepdims=True))
    return (weights / weights.sum(axis=-1, keepdims=True)) @ v


class ArchivedSDPA(unittest.TestCase):
    def test_all_components_against_hand_solution_and_explicit_masks(self):
        for device in ("cpu", "mps"):
            record = archive(device)
            self.assertEqual(record["device"], device)
            report = sdpa.audit(record)
            self.assertEqual(len(report["rows"]), 8)
            self.assertEqual([r["components"] for r in report["rows"]],
                             [16, 12, 8, 4, 48, 80, 32, 704])
            self.assertEqual(report["components_per_method"], 904)
            totals = dict.fromkeys(METHODS, 0)
            for index, (item, row, case) in enumerate(zip(
                    record["results"], report["rows"], sdpa.cases(), strict=True)):
                label, p, inputs = case
                if index < 4:
                    self.assertEqual((label, p), ("例题", index))
                    right, upper = BOOK[None, p:], BOOK[None, :4-p]
                else:
                    right = masked_product(inputs, p, p)
                    upper = masked_product(inputs, p, 0)
                gap = float(np.max(np.abs(right - upper)))
                self.assertEqual(gap == 0, p == 0)
                self.assertAlmostEqual(row["mask_gap"], gap, places=5)
                for key in METHODS:
                    with self.subTest(device=device, case=index, method=key):
                        want = upper if key == "upper_left" else right
                        got = np.asarray(item[key])
                        self.assertEqual(got.shape, want.shape)
                        np.testing.assert_allclose(got, want, rtol=3e-5, atol=3e-5)
                        self.assertEqual(row["first"][key], got[0, :, 0].tolist())
                        totals[key] += got.size
            self.assertEqual(totals, dict.fromkeys(METHODS, 904))

    def test_reject_unreported_components_and_exchanged_masks(self):
        original = archive("cpu")
        for key in METHODS:
            for h, i, d, value in (
                (0, 1, 0, 50.0), (0, 0, 1, 50.0), (1, 0, 0, 50.0),
                (1, -1, -1, float("nan")), (1, -1, -1, float("inf")),
                (1, -1, -1, "wrong"), (1, -1, -1, None),
            ):
                with self.subTest(method=key, index=(h, i, d), value=value):
                    data = deepcopy(original)
                    data["results"][-1][key][h][i][d] = value
                    with self.assertRaises(ValueError):
                        sdpa.audit(data)
            with self.subTest(replaced_mask=key):
                data = deepcopy(original)
                item = data["results"][2]
                item[key] = item["offset" if key == "upper_left" else "upper_left"]
                with self.assertRaises(ValueError):
                    sdpa.audit(data)

    def test_reject_bad_metadata_and_incomplete_or_misshapen_tensors(self):
        original = archive("mps")
        for change in (
            lambda x: x.update(dtype="float16"),
            lambda x: x.update(schema="unknown"),
            lambda x: x["results"].pop(),
            lambda x: x["results"].append(x["results"][-1]),
            lambda x: x["results"][0].update(prefix=False),
            lambda x: x["results"][3].update(shape=[1, 1, 4]),
            lambda x: x["results"][0].update(shape=[True, 4, 4]),
            lambda x: x["results"][0].update(shape=[1, 4., 4]),
            lambda x: x["results"][0]["square"][0][0].__setitem__(2, True),
            lambda x: x["results"][0].pop("upper_left"),
            lambda x: x["results"][0]["offset"][0].pop(),
            lambda x: x["results"][-1]["square"].pop(),
            lambda x: x["results"][5]["upper_left"][1][1].pop(),
            lambda x: x["results"][0].update(square=[[[2.0]]]),
        ):
            with self.subTest(line=change.__code__.co_firstlineno):
                data = deepcopy(original)
                change(data)
                with self.assertRaises(ValueError):
                    sdpa.audit(data)
