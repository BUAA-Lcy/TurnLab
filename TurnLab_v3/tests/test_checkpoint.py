"""Portable FP32 checkpoint layout, strict loading and cache namespaces."""
import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import warnings
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

try:
    import numpy as np
except ImportError:
    np = None
else:
    from turnlab import checkpoint as cp
    from turnlab.batch_model import BatchModel
    from turnlab.resume import ATOL, RTOL, Decoder


@unittest.skipUnless(np is not None, "Checking the model file requires NumPy")
class CheckpointTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "model.npz"
        self.source = Decoder(71)
        self.weights = cp.arrays(self.source)

    def test_layout_roundtrip_and_no_overwrite(self):
        self.assertEqual(len(cp.SHAPES), 14)
        self.assertEqual(cp.TOTAL, 18432)
        original = self.source.full((63, 8, 23, 1, 0))
        cp.save(self.path, self.weights)
        content = self.path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        values = cp.load(self.path, expected_sha256=digest)
        self.assertIsNone(self.source.checkpoint_sha256)
        self.assertEqual(values.checkpoint_sha256, digest)
        with np.load(self.path, allow_pickle=False) as raw:
            self.assertEqual(raw.files, list(cp.SHAPES))
            for key, tensor in cp.arrays(values).items():
                self.assertEqual(tensor.dtype, np.float32)
                self.assertEqual(tensor.shape, cp.SHAPES[key])
                self.assertFalse(tensor.flags.writeable)
                np.testing.assert_array_equal(raw[key], self.weights[key])
                np.testing.assert_array_equal(tensor, self.weights[key])
        result = values.full((63, 8, 23, 1, 0))
        for name in ("logits", "k", "v"):
            np.testing.assert_array_equal(getattr(result, name), getattr(original, name))
        with self.assertRaises(FileExistsError):
            cp.save(self.path, self.weights)
        self.assertEqual(self.path.read_bytes(), content)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            cp.load(self.path, expected_sha256="0"*64)
        other = self.path.parent / "other" / "weights.npz"
        unordered = dict(reversed(list(self.weights.items())))
        unordered["output"] = np.asfortranarray(unordered["output"])
        cp.save(other, unordered)
        self.assertEqual(content, other.read_bytes())

    def test_each_model_owns_its_snapshots_even_after_identical_reload(self):
        cp.save(self.path, self.weights)
        models = [self.source, Decoder(71), Decoder(7), cp.load(self.path),
                  cp.load(self.path), cp.load(cp.BUNDLED), cp.load(cp.BUNDLED)]
        self.assertEqual(models[-1].checkpoint_sha256, models[-2].checkpoint_sha256)
        self.assertNotEqual(models[-1].checkpoint_sha256, models[3].checkpoint_sha256)
        history = (32, 4, 33, 13, 34)
        more = history + (3, 1)
        for i, owner in enumerate(models):
            snapshot, *_ = owner.pause(history, page=2)
            for j, reader in enumerate(models):
                with self.subTest(source=i, target=j):
                    if i != j:
                        with self.assertRaisesRegex(ValueError, "another model"):
                            reader.resume(more, snapshot)
                        continue
                    resumed, full = reader.resume(more, snapshot), reader.full(more)
                    self.assertEqual(resumed.start, 4)
                    for got, want in ((resumed.logits, full.logits),
                                      (resumed.k, full.k[:, :, 4:]), (resumed.v, full.v[:, :, 4:])):
                        np.testing.assert_allclose(got, want, atol=ATOL, rtol=RTOL)

    def test_batch_decoder_uses_the_loaded_parameters(self):
        trained = cp.load(cp.BUNDLED)
        prompt = (32, 2, 33, 0, 34)
        engine = BatchModel(3, 2, verify=True, decoder=trained)
        self.assertIs(engine.model, trained)
        chosen = engine.step([dict(name="a", start=0, tokens=prompt,
                                   table=(2, 0, 1), history=prompt)])
        result = trained.full(prompt)
        self.assertEqual(chosen, {"a": int(result.logits.argmax())})
        self.assertFalse(np.allclose(result.logits, Decoder(7).full(prompt).logits))
        self.assertEqual(engine.stats["checked_rows"], 5)
        with self.assertRaises(ValueError):
            BatchModel(3, 2, decoder=self.weights)

    def test_invalid_arrays_are_not_written(self):
        for bad in (None, {}, dict(self.weights, bias=np.zeros(32))):
            with self.assertRaises(ValueError):
                cp.save(self.path, bad)
        matrix = self.weights["output"]
        for value in (matrix.tolist(), matrix.T, matrix.astype(np.float16),
                      matrix.astype(object), *[np.full_like(matrix, x) for x in (np.inf, np.nan)]):
            with self.assertRaisesRegex(ValueError, "output"):
                cp.save(self.path, dict(self.weights, output=value))
        self.assertFalse(self.path.exists())

    def members(self):
        cp.save(self.path, self.weights)
        with ZipFile(self.path) as z:
            return [(name, z.read(name)) for name in z.namelist()]

    def reject_archive(self, members, compression=ZIP_STORED):
        with ZipFile(self.path, "w", compression=compression) as z:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", "Duplicate name:", UserWarning)
                for key, data in members:
                    z.writestr(key, data)
        with self.assertRaises(ValueError):
            cp.load(self.path)

    def test_unexpected_members_and_storage(self):
        members = self.members()
        self.reject_archive(members[1:])
        self.reject_archive([members[1], *members[1:]])
        self.reject_archive([("unused.npy", members[0][1]), *members[1:]])
        self.reject_archive([*members, ("unexpected", b"")])
        self.reject_archive(members, ZIP_DEFLATED)
        self.reject_archive(list(reversed(members)) + [members[-1]])

    def test_npy_header_payload_shape_and_finiteness(self):
        members = self.members()
        key, raw = members[0]
        embedding = self.weights["embedding"]

        def binary(tensor, version=(1, 0)):
            f = BytesIO()
            np.lib.format.write_array(f, tensor, version=version, allow_pickle=False)
            return f.getvalue()

        # Retain the complete ZIP entry but leave the v1 NPY header unfinished.
        length = int.from_bytes(raw[8:10], "little")
        broken_header = raw[:10] + b"{".ljust(length-1) + b"\n" + raw[10+length:]
        invalid = [b"", b"truncated", broken_header, raw[:50], raw[:-1], raw+b"x", raw+b"x"*1025,
                   binary(embedding, (2, 0)), binary(embedding.T.copy()),
                   binary(np.asfortranarray(embedding)), binary(embedding.astype(">f4")),
                   binary(embedding.astype("<i4")), binary(np.full_like(embedding, np.nan)),
                   binary(np.full_like(embedding, np.inf))]
        header = BytesIO()
        np.lib.format.write_array_header_1_0(header, dict(
            descr="|O", fortran_order=False, shape=embedding.shape))
        invalid.append(header.getvalue()+embedding.tobytes())
        for index, data in enumerate(invalid):
            with self.subTest(format=index):
                self.reject_archive([(key, data), *members[1:]])

    def test_broken_archive_and_file_size_limit(self):
        members = self.members()
        original = self.path.read_bytes()
        corrupt = bytearray(original)
        corrupt[original.index(members[0][1])+150] ^= 1
        for data in (b"", b"not a zip", original[:-20], corrupt, bytes(cp.LIMIT+1)):
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                cp.load(self.path)


if __name__ == "__main__":
    unittest.main()
