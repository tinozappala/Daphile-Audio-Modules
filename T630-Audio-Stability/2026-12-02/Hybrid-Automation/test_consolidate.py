import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import consolidate as m


class ConsolidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "module.py").write_bytes(b"answer = 42\n")
        self.selection = {"schema": "daphile-publish-selection-v1", "targets": {"repository": "owner/repo"},
                          "public_files": [{"relative": "module.py", "github_path": "tools/module.py",
                          "classification": "public_original_source_or_documentation", "sha256": m.sha_bytes(b"answer = 42\n")}]}
        m.atomic(self.root / "PUBLISH_SELECTION.json", self.selection)

    def test_deterministic_archive_and_no_duplicate_after_receipts(self):
        first = m.prepare(self.root)
        pending = m.read_json(self.root / "PUBLISH_PENDING.json")
        blob = Path(pending["public"]["archive_path"]).read_bytes()
        m.atomic(self.root / "PUBLISH_RECEIPTS.json", {"github": {"fingerprint": first["fingerprint"]},
                 "drive_sources": {"fingerprint": first["fingerprint"]}})
        second = m.prepare(self.root)
        self.assertFalse(second["github_needed"])
        self.assertFalse(second["drive_sources_needed"])
        self.assertEqual(blob, Path(pending["public"]["archive_path"]).read_bytes())
        self.assertFalse(second["model_invoked"])

    def test_changed_source_refused(self):
        (self.root / "module.py").write_bytes(b"answer = 43\n")
        with self.assertRaises(RuntimeError):
            m.prepare(self.root)
        self.assertFalse((self.root / "PUBLISH_PENDING.json").exists())

    def test_private_continuity_never_enters_public_archive(self):
        (self.root / "continuity").mkdir()
        raw = b"PRIVATE DEVICE STATE\n"
        (self.root / "continuity/PROMPT_CONTINUITA_DAPHILE_LATEST.txt").write_bytes(raw)
        m.atomic(self.root / "continuity/LATEST.json", {"prompt_sha256": m.sha_bytes(raw), "slot_utc": "2026-12-02T00:00:00Z"})
        m.prepare(self.root)
        p = m.read_json(self.root / "PUBLISH_PENDING.json")
        self.assertEqual(p["private_continuity"]["classification"], "private_drive_only")
        with zipfile.ZipFile(p["public"]["archive_path"]) as z:
            self.assertEqual(set(z.namelist()), {"module.py", "PUBLIC_MANIFEST.json"})
            self.assertNotIn(raw, b"".join(z.read(x) for x in z.namelist()))


if __name__ == "__main__":
    unittest.main()
