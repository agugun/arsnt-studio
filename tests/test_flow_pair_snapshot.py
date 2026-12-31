"""Regression coverage for the actual Flow pair's read-only evidence check."""
from pathlib import Path
import runpy
import tempfile
import unittest


snapshot = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                              'tools' / 'verify-spe-flow-pair.py'))['snapshot']


class TestFlowPairSnapshot(unittest.TestCase):
    def test_only_exact_sqlite_shm_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'files').mkdir()
            protected = ('opm.db', 'opm.db-wal', 'opm.db-journal',
                         'files/SPE1.INIT', 'files/opm.db-shm', 'other.db-shm')
            for name in protected:
                (root / name).write_bytes(b'original')

            before = snapshot(root)
            self.assertEqual(set(before), set(protected))
            shm = root / 'opm.db-shm'
            shm.write_bytes(b'reader lock')
            self.assertEqual(snapshot(root), before)
            shm.write_bytes(b'another reader lock')
            self.assertEqual(snapshot(root), before)
            shm.unlink()
            self.assertEqual(snapshot(root), before)

            for name in protected:
                with self.subTest(name=name):
                    path = root / name
                    path.write_bytes(b'changed')
                    self.assertNotEqual(snapshot(root), before)
                    path.write_bytes(b'original')
                    path.unlink()
                    self.assertNotEqual(snapshot(root), before)
                    path.write_bytes(b'original')

            (root / 'files' / 'unexpected').write_bytes(b'new')
            self.assertNotEqual(snapshot(root), before)


if __name__ == '__main__':
    unittest.main()
