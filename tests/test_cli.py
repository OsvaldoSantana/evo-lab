"""Actual CLI and persistent ledger end-to-end in fresh processes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def invoke(self, *args, hashseed="3"):
        return subprocess.run(
            [sys.executable, "-m", "evo", *map(str, args)],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONHASHSEED": hashseed},
            text=True,
            capture_output=True,
            timeout=30,
        )

    def test_export_replay_sqlite_and_hash_seed(self):
        with tempfile.TemporaryDirectory() as td:
            a, b, db = (Path(td) / n for n in ("a.json", "b.json", "store.db"))
            first = self.invoke(
                "demo",
                "--seed",
                42,
                "--database",
                db,
                "--run-id",
                "p0",
                "--output",
                a,
                hashseed="1",
            )
            second = self.invoke("demo", "--seed", 42, "--output", b, hashseed="123")
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertTrue(json.loads(first.stdout)["verified_ledger"])
            verified = self.invoke("ledger-check", db, "p0", a, hashseed="789")
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertEqual(json.loads(verified.stdout)["score"], 1)
            self.assertTrue(json.loads(verified.stdout)["verified_replay"])
            duplicate = self.invoke("demo", "--database", db, "--run-id", "p0")
            self.assertNotEqual(duplicate.returncode, 0)
            original = a.read_bytes()
            overwrite = self.invoke("demo", "--output", a)
            self.assertNotEqual(overwrite.returncode, 0)
            self.assertEqual(a.read_bytes(), original)
