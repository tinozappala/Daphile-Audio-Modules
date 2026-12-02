"""Portable unit tests; no account, network or remote-system access."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import continuity


FIXTURE_APPENDIX = (
    continuity.APPENDIX_MARKER + b"\r\n\r\n"
    + "Test dell'appendice: byte originali, perché integrità è essenziale.\r\n".encode("utf-8")
    + b"No normalization.\r\nEOF-without-newline"
)
FIXTURE_HASH = hashlib.sha256(FIXTURE_APPENDIX).hexdigest()


class ContinuityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "HYBRID_CLI"
        self.current = self.base / "CURRENT.json"
        self.source = self.base / "SOURCE_PROMPT_POST_P1_S04.txt"
        self.source.write_bytes(b"Historic source body.\n\n" + FIXTURE_APPENDIX)
        self.current_data = {
            "baseline": {"profile": "P0", "rme": "0.5.23", "historical": True},
            "constraints": ["B12 excluded", "B14 excluded", "no E:/music/NAS writes"],
            "jobs": [{"id": "S04", "status": "DONE"}, {"id": "uncertain", "status": "INCERTI"}],
            "physical_work": {"status": "NEEDS_RECONCILIATION"},
            "integers": [9223372036854775807, 18446744073709551615, -9223372036854775808],
        }
        self.write_current()
        self.now = datetime(2026, 12, 2, 12, 2, 13, tzinfo=timezone.utc)
        self.hash_patch = patch.object(continuity, "APPENDIX_SHA256", FIXTURE_HASH)
        self.hash_patch.start()
        self.addCleanup(self.hash_patch.stop)

    def write_current(self) -> None:
        self.current.write_bytes(json.dumps(self.current_data, ensure_ascii=False).encode("utf-8"))

    def generate(self, now: datetime | None = None) -> dict:
        return continuity.generate(self.root, self.current, self.source, self.now if now is None else now)

    def test_appendix_exact_and_latest_hash_consistent(self) -> None:
        result = self.generate()
        prompt = Path(result["latest_path"]).read_bytes()
        appendix_start = prompt.index(continuity.APPENDIX_MARKER)
        self.assertEqual(prompt[appendix_start:], FIXTURE_APPENDIX)
        self.assertEqual(hashlib.sha256(prompt[appendix_start:]).hexdigest(), FIXTURE_HASH)
        manifest = json.loads(Path(result["latest_metadata_path"]).read_bytes())
        self.assertEqual(manifest["prompt_sha256"], hashlib.sha256(prompt).hexdigest())
        self.assertEqual(Path(result["snapshot_path"]).read_bytes(), prompt)
        self.assertEqual(Path(result["snapshot_metadata_path"]).read_bytes(), Path(result["latest_metadata_path"]).read_bytes())
        self.assertFalse(manifest["remote_observation_performed"])
        self.assertEqual(manifest["web_chat_observation"], "NOT_OBSERVED")

    def test_complete_current_preserves_large_integers(self) -> None:
        result = self.generate()
        text = Path(result["latest_path"]).read_bytes().decode("utf-8")
        block = text.split("===== INIZIO CURRENT JSON CANONICO =====\n", 1)[1]
        block = block.split("===== FINE CURRENT JSON CANONICO =====", 1)[0]
        copied = json.loads(block)
        self.assertEqual(copied, self.current_data)
        self.assertTrue(all(type(number) is int for number in copied["integers"]))
        self.assertIn("18446744073709551615", block)
        self.assertIn("osservazioni\nstoriche", text)
        self.assertIn("19bbe61f-b5e4-4b13-afbb-3cb0f47a9c1d", text)
        self.assertIn("0a31cc9d-15d5-44b6-895a-2ce4a0d0d750", text)

    def test_corrupt_or_missing_appendix_refused_before_any_output(self) -> None:
        for data in (b"missing marker", b"prefix\n" + FIXTURE_APPENDIX + b"\n"):
            with self.subTest(data=data[:20]):
                self.source.write_bytes(data)
                with self.assertRaises(continuity.ContinuityError):
                    self.generate()
                self.assertFalse(self.root.exists())

    def test_same_slot_idempotent_even_when_current_changes(self) -> None:
        first = self.generate()
        output_paths = [Path(first[key]) for key in (
            "latest_path", "latest_metadata_path", "snapshot_path", "snapshot_metadata_path"
        )]
        before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in output_paths}
        self.current_data["physical_work"] = {"status": "NEW_READ_ONLY_CHECK_PENDING"}
        self.write_current()
        second = self.generate(self.now.replace(minute=14, second=59))
        self.assertTrue(second["reused_snapshot"])
        self.assertTrue(second["current_changed_since_snapshot"])
        self.assertFalse(second["latest_updated"])
        self.assertEqual(second["snapshot_path"], first["snapshot_path"])
        for path, expected in before.items():
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), expected)

    def test_latest_repaired_from_existing_snapshot(self) -> None:
        first = self.generate()
        snapshot_bytes = Path(first["snapshot_path"]).read_bytes()
        snapshot_stat = Path(first["snapshot_path"]).stat().st_mtime_ns
        Path(first["latest_path"]).write_bytes(b"interrupted or corrupt latest")
        Path(first["latest_metadata_path"]).write_bytes(b"{}")
        second = self.generate()
        self.assertTrue(second["reused_snapshot"])
        self.assertTrue(second["latest_updated"])
        self.assertEqual(Path(second["latest_path"]).read_bytes(), snapshot_bytes)
        manifest = json.loads(Path(second["latest_metadata_path"]).read_bytes())
        self.assertEqual(manifest["prompt_sha256"], hashlib.sha256(snapshot_bytes).hexdigest())
        self.assertEqual(Path(first["snapshot_path"]).stat().st_mtime_ns, snapshot_stat)

    def test_new_slot_preserves_previous_snapshot_and_includes_new_current(self) -> None:
        first = self.generate()
        old_prompt = Path(first["snapshot_path"]).read_bytes()
        self.current_data["new_evidence"] = "read-only result, not a mutator replay"
        self.write_current()
        second = self.generate(self.now + timedelta(minutes=15))
        self.assertFalse(second["reused_snapshot"])
        self.assertNotEqual(first["snapshot_path"], second["snapshot_path"])
        self.assertEqual(Path(first["snapshot_path"]).read_bytes(), old_prompt)
        self.assertIn(b"new_evidence", Path(second["snapshot_path"]).read_bytes())

    def test_missing_current_never_fabricates_completion(self) -> None:
        self.current = self.base / "MISSING_CURRENT.json"
        with self.assertRaises(FileNotFoundError):
            self.generate()
        self.assertFalse(self.root.exists())

    def test_invalid_or_ambiguous_current_refused(self) -> None:
        invalid = (b"{", b"{}", b"[]", b'{"status":"DONE","status":"INCERTI"}',
                   b'{"cpu":NaN}', b'{"cpu":1e9999}')
        for raw in invalid:
            with self.subTest(raw=raw):
                self.current.write_bytes(raw)
                with self.assertRaises(continuity.ContinuityError):
                    self.generate()
                self.assertFalse(self.root.exists())

    def test_missing_state_explicitly_unknown_and_existing_state_preserved(self) -> None:
        first = self.generate()
        self.assertFalse(first["state_present"])
        self.assertIsNone(first["state_sha256"])
        self.assertIn(b"STATE.json assente: stato del controllore NON OSSERVATO", Path(first["latest_path"]).read_bytes())
        state = {"lease": {"owner": "existing-owner", "expires_ns": 1796210420123456789},
                 "status": "OBSERVATION_ONLY"}
        raw = json.dumps(state).encode("utf-8")
        (self.root / "STATE.json").write_bytes(raw)
        second = self.generate(self.now + timedelta(minutes=15))
        self.assertTrue(second["state_present"])
        self.assertEqual(second["state_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertIn(b"1796210420123456789", Path(second["latest_path"]).read_bytes())
        self.assertEqual((self.root / "STATE.json").read_bytes(), raw)

    def test_corrupt_snapshot_is_never_replaced_or_trusted(self) -> None:
        first = self.generate()
        latest_before = Path(first["latest_path"]).read_bytes()
        corrupt = b"corrupt immutable snapshot"
        Path(first["snapshot_path"]).write_bytes(corrupt)
        with self.assertRaises(continuity.ContinuityError):
            self.generate()
        self.assertEqual(Path(first["snapshot_path"]).read_bytes(), corrupt)
        self.assertEqual(Path(first["latest_path"]).read_bytes(), latest_before)

    def test_traversal_relative_and_naive_time_refused(self) -> None:
        for root in (Path("relative"), self.base / "intermediate" / ".." / "unsafe"):
            with self.subTest(root=root):
                with self.assertRaises(continuity.UnsafePathError):
                    continuity.generate(root, self.current, self.source, self.now)
        with self.assertRaises(continuity.ContinuityError):
            self.generate(datetime(2026, 12, 2, 12, 0))
        self.assertFalse(self.root.exists())

    def test_timezone_is_normalized_to_utc_slot(self) -> None:
        result = self.generate(datetime(2026, 12, 2, 13, 14, 59, tzinfo=timezone(timedelta(hours=1))))
        self.assertEqual(result["slot_utc"], "2026-12-02T12:00:00Z")

    def test_symlink_destinations_cannot_redirect_writes(self) -> None:
        outside = self.base / "outside"
        outside.mkdir()
        protected = outside / "protected.txt"
        protected.write_bytes(b"do not modify")
        probe = self.base / "probe-link"
        try:
            probe.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic-link creation is not permitted on this host")
        with self.assertRaises(continuity.UnsafePathError):
            continuity.generate(probe / "nested", self.current, self.source, self.now)
        self.assertFalse((outside / "nested").exists())
        self.root.mkdir()
        output = self.root / "continuity"
        output.mkdir()
        (output / continuity.LATEST_NAME).symlink_to(protected)
        with self.assertRaises(continuity.UnsafePathError):
            self.generate()
        self.assertEqual(protected.read_bytes(), b"do not modify")
        self.assertTrue((output / continuity.LATEST_NAME).is_symlink())
        self.assertFalse((output / continuity.LATEST_METADATA_NAME).exists())


class OriginalAppendixTests(unittest.TestCase):
    def test_original_source_when_available(self) -> None:
        configured = os.environ.get("DAPHILE_CONTINUITY_TEST_SOURCE")
        candidates = ([Path(configured)] if configured else []) + [
            Path(__file__).parent / "SOURCE_PROMPT_POST_P1_S04.txt",
            Path(__file__).parent.parent / "SOURCE_PROMPT_POST_P1_S04.txt",
            Path("/workspace/scratch/8d0bd2e09f47/upload/PROMPT_CONTINUITA_DAPHILE_20261202_POST_P1_S04(1).txt"),
        ]
        source = next((path for path in candidates if path.is_file()), None)
        if source is None:
            self.skipTest("Set DAPHILE_CONTINUITY_TEST_SOURCE to test the original attachment")
        original = source.read_bytes()
        appendix = original[original.index(continuity.APPENDIX_MARKER):]
        self.assertEqual(hashlib.sha256(appendix).hexdigest(), continuity.APPENDIX_SHA256)
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            current = base / "CURRENT.json"
            current.write_bytes(b'{"baseline":{"historical":true},"jobs":[]}')
            result = continuity.generate(base / "HYBRID_CLI", current, source,
                                         datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc))
            output = Path(result["latest_path"]).read_bytes()
            self.assertEqual(output[output.index(continuity.APPENDIX_MARKER):], appendix)


if __name__ == "__main__":
    unittest.main(verbosity=2)
