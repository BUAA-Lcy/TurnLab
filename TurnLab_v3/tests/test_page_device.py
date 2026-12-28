"""Check both FP32 archives and the boundary between shared and divergent histories."""
from base64 import b64encode, b64decode
from copy import deepcopy
from hashlib import sha256
import json
import unittest

try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint, page_device, page_eval, page_task
    from turnlab.resume import ATOL, RTOL, Decoder


@unittest.skipUnless(np is not None, "Checking the device records requires NumPy")
class DeviceRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = checkpoint.load()
        cls.truth = page_eval.reference(cls.model, page_task.cases())
        cls.truth.flags.writeable = False
        cls.archives = {dev: json.loads((checkpoint.EXAMPLE / f"{dev}.json").read_text(encoding="utf8"))
                        for dev in ("cpu", "mps")}
        cls.cpu = cls.archives["cpu"]
        cls.observed = page_device.unpack(cls.cpu, cls.model)

    def compare(self, data, truth=None):
        return page_device.compare(data, self.model, self.truth if truth is None else truth)

    def modified(self, values):
        """Refresh the bytes and token choices to reach the numerical checks."""
        raw = np.ascontiguousarray(values, dtype="<f4").tobytes()
        return dict(self.cpu, data=b64encode(raw).decode("ascii"), sha256=sha256(raw).hexdigest(),
                    selected=values[:, 4:, :64].argmax(axis=2).tolist())

    def test_both_actual_devices_every_component_and_choice(self):
        for dev, record in self.archives.items():
            with self.subTest(device=dev):
                buf = b64decode(record["data"], validate=True)
                self.assertEqual(len(buf), 200704 * 4)
                self.assertEqual(sha256(buf).hexdigest(), record["sha256"])
                values = np.frombuffer(buf, "<f4").reshape(224, 7, 128)
                np.testing.assert_allclose(values, self.truth, atol=ATOL, rtol=RTOL, equal_nan=False)
                result = self.compare(record)
                self.assertEqual(result["device"], dev)
                self.assertTrue(result["passed"])
                self.assertIsNone(result["first_token"])
                self.assertIsNone(result["first_value"])
                self.assertEqual((result["rows"], result["components"], result["tokens"]),
                                 (1568, 200704, 672))
                self.assertEqual(record["selected"], self.truth[:, 4:, :64].argmax(axis=2).tolist())
                errors = np.abs(values.astype(float) - self.truth)
                self.assertEqual(result["max_abs"], {part: float(errors[:, :, a:b].max())
                                 for part, a, b in (("logits", 0, 64), ("k", 64, 96), ("v", 96, 128))})

    def test_first_different_choice_even_within_numerical_tolerance(self):
        index = 17
        for step in range(3):
            with self.subTest(step=step):
                row = 4 + step
                # Make the choice ambiguous. The reference chooses ID 0 on a tie.
                truth, values = self.truth.copy(), self.observed.copy()
                truth[index, row, :64] = values[index, row, :64] = 0
                values[index, row, 1] = ATOL / 2
                # The next rows may pick the same tokens again, but their inputs
                # still differ. None of their values enter the comparison.
                values[index, row+1:, 64:] = 10000
                record = self.modified(values)
                result = self.compare(record, truth)
                self.assertFalse(result["passed"])
                self.assertIsNone(result["first_value"])
                self.assertLess(max(result["max_abs"].values()), 0.001)
                page, pos = page_task.cases()[index]
                common = list(page_task.prompt(page, pos)) + record["selected"][index][:step]
                self.assertEqual(result["first_token"], dict(
                    page=page, pos=pos, row=row, inputs=common, step=step, expected=0, actual=1))
                masked = 2 - step
                self.assertEqual(result["rows"], 1568-masked)
                self.assertEqual(result["components"], (1568-masked)*128)
                self.assertEqual(result["tokens"], 672-masked)
                # A wrong value on the differing prediction itself is still compared.
                values[index, row, 95] += 2
                failure = self.compare(self.modified(values), truth)["first_value"]
                self.assertEqual((failure["component"], failure["row"], failure["inputs"]),
                                 (95, row, common))

    def test_relative_and_absolute_tolerance_includes_equality(self):
        truth = self.truth.copy()
        values = self.observed.copy()
        # Both numbers and their difference are exactly representable in FP32.
        # (1 + 1077/2048) * 3e-5 = 3/65536.
        i, j, k = 5, 2, 101
        ref = -1077 / 2048
        threshold = ATOL + RTOL * abs(ref)
        self.assertEqual(threshold, 3 / 65536)
        truth[i, j, k] = ref
        values[i, j, k] = ref + threshold
        self.assertEqual(float(values[i, j, k])-ref, threshold)
        self.assertTrue(self.compare(self.modified(values), truth)["passed"])
        values[i, j, k] = np.nextafter(values[i, j, k], np.float32(np.inf))
        result = self.compare(self.modified(values), truth)
        self.assertFalse(result["passed"])
        self.assertIsNone(result["first_token"])
        self.assertEqual(result["first_value"], dict(
            page=2, pos=5, row=j, inputs=[32, 2, 33], component=k,
            expected=ref, actual=float(values[i, j, k])))

    def test_swapped_kv_or_wrong_prefill_preserves_choices_but_fails(self):
        values = self.observed.copy()
        values[:, :, 64:96], values[:, :, 96:] = self.observed[:, :, 96:], self.observed[:, :, 64:96]
        result = self.compare(self.modified(values))
        self.assertFalse(result["passed"])
        self.assertIsNone(result["first_token"])
        self.assertEqual(result["first_value"]["component"], 64)
        self.assertEqual(result["first_value"]["inputs"], [32])
        values[10, 0, 5] += 8
        values[0, 0, 7] += 1
        self.assertEqual(self.compare(self.modified(values))["first_value"]["component"], 7)
        values[0, 0, 64] = np.nan
        with self.assertRaisesRegex(ValueError, "非有限"):
            self.compare(self.modified(values))
        with self.assertRaises(ValueError):
            self.compare(self.cpu, values)
        with self.assertRaises(ValueError):
            self.compare(self.cpu, self.truth[:, :-1])

    def test_reject_malformed_archives_and_stale_identity(self):
        base = self.cpu
        for change in (dict(schema="turnlab/page-device/2"), dict(model=""), dict(device="gpu"),
                       dict(dtype=">f4"), dict(hardware=" "), dict(torch=None), dict(numpy=[]),
                       dict(layout=["logits", "v", "k"]), dict(shape=[224, 7.0, 128]),
                       dict(questions=base["questions"][::-1]), dict(sha256="0"*64),
                       dict(data=base["data"][:-4]), dict(data="?"+base["data"][1:]),
                       dict(selected=base["selected"][:-1])):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                self.compare(dict(base, **change))
        for bad in ([1, 2, -1], [1, 2, 64], [True, 1, 2], [0, 1], [1, 2, 3.0]):
            record = deepcopy(base)
            record["selected"][0] = bad
            with self.assertRaisesRegex(ValueError, "选择记录"):
                self.compare(record)
        record = deepcopy(base)
        record["selected"][0][1] = (record["selected"][0][1]+1) % 64
        with self.assertRaisesRegex(ValueError, "最大项"):
            self.compare(record)
        record = deepcopy(base)
        record["questions"][0][1] = False
        with self.assertRaises(ValueError):
            self.compare(record)
        with self.assertRaises(ValueError):
            page_device.unpack(base, Decoder(7))


if __name__ == "__main__":
    unittest.main()
