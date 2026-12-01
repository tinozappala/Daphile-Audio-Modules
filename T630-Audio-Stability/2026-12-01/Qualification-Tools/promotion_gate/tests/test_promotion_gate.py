"""Synthetic adversarial fixtures; these are never physical qualification."""
import copy
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import promotion_gate as gate

NOW = dt.datetime(2000, 1, 1, 12, 0, tzinfo=dt.timezone.utc)


class EvidenceFixture:
    def __init__(self, root):
        self.root = root
        self.assets = {}
        for role in sorted(gate.REQUIRED_ASSETS):
            self.assets[role] = self.blob("payload/" + role, ("SYNTHETIC BASELINE " + role).encode())
        self.baseline = dict(firmware="fixture-A", module_version="fixture-A", kernel="fixture-kernel",
                             module_sha256=self.assets["module"]["sha256"])
        self.candidate_module = self.blob("payload/candidate-module", b"SYNTHETIC CANDIDATE MODULE")
        self.candidate_image = self.blob("payload/candidate-image", b"SYNTHETIC CANDIDATE IMAGE")
        self.candidate = dict(self.baseline, firmware="fixture-B", module_version="fixture-B",
                              module_sha256=self.candidate_module["sha256"])
        self.before_generation = dict(boot_id="fixture-before-boot", worker_start="111")
        self.trial_generation = dict(boot_id="fixture-trial-boot", worker_start="222")
        self.after_generation = dict(boot_id="fixture-after-boot", worker_start="333")
        common = dict(schema=gate.SCHEMA, scope="physical", device_id="SYNTHETIC-DEVICE")
        self.admission = dict(common, observed_at="2000-01-01T11:59:30+00:00", release=self.baseline,
                              generation=self.after_generation, assets=self.assets, scan_running=False,
                              conflicting_jobs=[], recovery_required=False, telemetry_failures=0)
        self.backup_manifest = dict(schema=gate.SCHEMA, assets=self.assets)
        self.backup = dict(common, captured_at="2000-01-01T11:00:00+00:00", release=self.baseline,
                           generation=self.before_generation, capture_quiescent=True)
        trial_assets = dict(self.assets, module=self.candidate_module, boot_primary=self.candidate_image)
        phases = []
        for name, minute, rel, gen, items in (
            ("before", "01", self.baseline, self.before_generation, self.assets),
            ("trial", "10", self.candidate, self.trial_generation, trial_assets),
            ("after", "20", self.baseline, self.after_generation, self.assets),
        ):
            phases.append(dict(observed_at="2000-01-01T11:" + minute + ":00+00:00", release=rel,
                               generation=gen, assets=items, config_restored=True, health_verified=True,
                               raw_evidence=self.blob("raw/" + name, ("SYNTHETIC RAW " + name).encode())))
        self.rollback = dict(common, method="boot-and-data-restore", result="PASS",
                             purpose="rollback-mechanism-rehearsal",
                             restored_components=sorted(gate.REQUIRED_RESTORES),
                             before=phases[0], trial=phases[1], after=phases[2])
        self.candidate_manifest = dict(schema=gate.SCHEMA, release=self.candidate,
                                       artifacts=dict(module=self.candidate_module, image=self.candidate_image))
        self.index = dict(schema=gate.SCHEMA, policy=dict(device_id="SYNTHETIC-DEVICE", candidate_kind="B08",
                          rollback_purpose="rollback-mechanism-rehearsal",
                          baseline=self.baseline, candidate=self.candidate,
                          max_admission_age_seconds=300, max_backup_age_seconds=7200))
        self.sync()

    def blob(self, path, raw):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return dict(path=path, size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())

    def record(self, name, data):
        return self.blob(name + ".json", json.dumps(data, sort_keys=True).encode())

    def sync(self):
        self.backup["manifest"] = self.record("backup_manifest", self.backup_manifest)
        for name in ("admission", "backup", "rollback", "candidate_manifest"):
            self.index[name] = self.record(name, getattr(self, name))
        self.record("index", self.index)

    def evaluate(self):
        return gate.evaluate(self.root, self.index, NOW)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.f = EvidenceFixture(self.root)

    def blocked(self, stage=None):
        result = self.f.evaluate()
        self.assertEqual(result["status"], "NOT_READY")
        self.assertFalse(result["authorized_to_install"])
        self.assertFalse(result["eligible_for_independent_physical_review"])
        if stage:
            self.assertTrue(any(x["stage"] == stage for x in result["blockers"]), result)
        return result

    def test_synthetic_consistency_is_not_install_authorization(self):
        result = self.f.evaluate()
        self.assertEqual(result["status"], "CONSISTENT_INPUTS_PHYSICAL_REVIEW_REQUIRED")
        self.assertFalse(result["authorized_to_install"])
        self.assertFalse(result["candidate_qualified"])
        self.assertEqual(result["time_source"], "explicit-replay")

    def test_main_missing_index_preserves_failure_contract(self):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
            code = gate.main(["--evidence-dir", str(self.root), "--index", "missing.json", "--now", "invalid-replay-time"])
        result = json.loads(stdout.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "NOT_READY")
        self.assertFalse(result["authorized_to_install"])
        self.assertFalse(result["candidate_qualified"])
        self.assertFalse(result["eligible_for_independent_physical_review"])
        self.assertEqual(result["qualification_scope"], "offline-evidence-consistency-only")
        self.assertIsNone(result["evaluated_at_utc"])
        self.assertEqual(result["time_source"], "not-evaluated")

    def test_generic_mechanism_rehearsal_never_qualifies_untested_candidate(self):
        self.f.rollback["trial"]["release"] = dict(self.f.candidate, firmware="fixture-unrelated-probe")
        self.f.sync()
        result = self.f.evaluate()
        self.assertTrue(result["eligible_for_independent_physical_review"])
        self.assertEqual(result["rollback_purpose"], "rollback-mechanism-rehearsal")
        self.assertFalse(result["candidate_qualified"])

    def test_cross_boot_backup_and_return_are_allowed(self):
        self.assertNotEqual(self.f.backup["generation"], self.f.admission["generation"])
        self.assertTrue(self.f.evaluate()["eligible_for_independent_physical_review"])

    def test_module_trial_can_share_initial_boot(self):
        self.f.rollback["trial"]["generation"] = dict(self.f.before_generation, worker_start="112")
        self.f.sync()
        self.assertTrue(self.f.evaluate()["eligible_for_independent_physical_review"])

    def test_native_image_trial_can_retain_same_module(self):
        self.f.index["policy"]["candidate_kind"] = "NATIVE"
        self.f.rollback["trial"]["release"] = dict(self.f.baseline, firmware="fixture-native")
        self.f.rollback["trial"]["assets"] = dict(self.f.assets, boot_primary=self.f.candidate_image)
        self.f.sync()
        self.assertTrue(self.f.evaluate()["eligible_for_independent_physical_review"])

    def test_native_must_exercise_different_primary_image(self):
        self.f.index["policy"]["candidate_kind"] = "NATIVE"
        self.f.rollback["trial"]["assets"] = self.f.assets
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_native_cannot_relabel_same_boot_as_trial(self):
        self.f.index["policy"]["candidate_kind"] = "NATIVE"
        self.f.rollback["trial"]["release"] = dict(self.f.baseline)
        self.f.rollback["trial"]["generation"] = dict(self.f.before_generation)
        self.f.rollback["trial"]["assets"] = dict(self.f.assets, boot_primary=self.f.candidate_image)
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_native_trial_release_and_module_assets_must_agree(self):
        self.f.index["policy"]["candidate_kind"] = "NATIVE"
        self.f.rollback["trial"]["release"] = dict(self.f.baseline, firmware="fixture-native")
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_native_distinct_boot_without_distinct_running_release_is_rejected(self):
        self.f.index["policy"]["candidate_kind"] = "NATIVE"
        self.f.rollback["trial"]["release"] = dict(self.f.baseline)
        self.f.rollback["trial"]["assets"] = dict(self.f.assets, boot_primary=self.f.candidate_image)
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_native_trial_cannot_share_return_boot_with_new_worker(self):
        self.f.index["policy"]["candidate_kind"] = "NATIVE"
        self.f.rollback["trial"]["generation"] = dict(self.f.after_generation, worker_start="different-worker")
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_candidate_qualification_cannot_be_substituted_for_mechanism_rehearsal(self):
        self.f.index["policy"]["rollback_purpose"] = "candidate-qualification"
        self.blocked("policy")

    def test_record_purpose_must_match_explicit_policy(self):
        self.f.rollback["purpose"] = "candidate-qualification"
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_vm_rollback_is_rejected(self):
        self.f.rollback["scope"] = "vm"
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_fixture_backup_is_rejected(self):
        self.f.backup["scope"] = "fixture"
        self.f.sync()
        self.blocked("fresh_backup_bytes")

    def test_vm_admission_is_rejected(self):
        self.f.admission["scope"] = "vm"
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_different_device_is_rejected(self):
        self.f.rollback["device_id"] = "ANOTHER-SYNTHETIC-DEVICE"
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_pre_baseline_backup_is_rejected(self):
        self.f.backup["release"] = dict(self.f.baseline, module_version="fixture-older")
        self.f.sync()
        self.blocked("fresh_backup_bytes")

    def test_stale_admission_is_rejected(self):
        self.f.admission["observed_at"] = "2000-01-01T10:00:00+00:00"
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_future_admission_is_rejected(self):
        self.f.admission["observed_at"] = "2000-01-01T12:01:00+00:00"
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_stale_backup_is_rejected(self):
        self.f.backup["captured_at"] = "1999-12-31T12:00:00+00:00"
        self.f.sync()
        self.blocked("fresh_backup_bytes")

    def test_timestamp_without_zone_is_rejected(self):
        self.f.admission["observed_at"] = "2000-01-01T11:59:30"
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_scanner_running_is_rejected(self):
        self.f.admission["scan_running"] = True
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_recovery_required_is_rejected(self):
        self.f.admission["recovery_required"] = True
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_conflicting_job_is_rejected(self):
        self.f.admission["conflicting_jobs"] = ["synthetic-work"]
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_false_is_not_zero_telemetry_counter(self):
        self.f.admission["telemetry_failures"] = False
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_unquiescent_capture_is_rejected(self):
        self.f.backup["capture_quiescent"] = False
        self.f.sync()
        self.blocked("fresh_backup_bytes")

    def test_empty_manifest_cannot_pass(self):
        self.f.backup_manifest["assets"] = {}
        self.f.sync()
        self.blocked("fresh_backup_bytes")

    def test_missing_asset_is_rejected(self):
        self.f.backup_manifest["assets"] = dict(self.f.assets)
        self.f.backup_manifest["assets"].pop("queue")
        self.f.sync()
        self.blocked("fresh_backup_bytes")

    def test_modified_backup_payload_is_rejected(self):
        (self.root / self.f.assets["settings"]["path"]).write_bytes(b"CHANGED")
        self.blocked("fresh_backup_bytes")

    def test_backup_manifest_hash_is_verified(self):
        (self.root / "backup_manifest.json").write_bytes(b"{}")
        self.blocked("fresh_backup_bytes")

    def test_candidate_bytes_are_verified(self):
        (self.root / self.f.candidate_image["path"]).write_bytes(b"WRONG IMAGE")
        self.blocked("candidate_artifact_bytes")

    def test_candidate_module_pin_is_verified(self):
        self.f.candidate_manifest["artifacts"]["module"] = self.f.assets["module"]
        self.f.sync()
        self.blocked("candidate_artifact_bytes")

    def test_same_candidate_and_baseline_is_rejected(self):
        self.f.index["policy"]["candidate"] = self.f.baseline
        self.blocked("policy")

    def test_boot_only_fallback_cannot_qualify_data_rollback(self):
        self.f.rollback["method"] = "boot-fallback-only"
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_incomplete_restore_coverage_is_rejected(self):
        self.f.rollback["restored_components"].remove("module")
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_b08_same_data_module_trial_is_rejected(self):
        self.f.rollback["trial"]["release"] = self.f.baseline
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_same_before_after_boot_is_rejected(self):
        self.f.rollback["after"]["generation"] = dict(self.f.before_generation, worker_start="444")
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_same_trial_after_generation_is_rejected(self):
        self.f.rollback["trial"]["generation"] = self.f.after_generation
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_stale_return_generation_is_rejected(self):
        self.f.rollback["after"]["generation"] = dict(self.f.after_generation, worker_start="outdated")
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_reverse_chronology_is_rejected(self):
        self.f.rollback["trial"]["observed_at"] = "2000-01-01T11:21:00+00:00"
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_after_contents_are_compared(self):
        self.f.rollback["after"]["assets"] = dict(self.f.assets, settings=self.f.assets["profile"])
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_restore_flags_are_not_optional(self):
        self.f.rollback["after"]["config_restored"] = False
        self.f.sync()
        self.blocked("physical_return_evidence")

    def test_missing_raw_evidence_is_rejected(self):
        (self.root / self.f.rollback["trial"]["raw_evidence"]["path"]).unlink()
        self.blocked("physical_return_evidence")

    def test_all_missing_evidence_returns_multiple_blockers(self):
        for key in ("admission", "backup", "rollback", "candidate_manifest"):
            self.f.index[key] = None
        self.assertEqual(len(self.blocked()["blockers"]), 4)

    def test_duplicate_json_keys_are_rejected(self):
        self.f.index["admission"] = self.f.blob("duplicates.json", b'{"schema":1,"schema":2}')
        self.blocked("fresh_physical_admission")

    def test_nonfinite_json_is_rejected(self):
        self.f.index["admission"] = self.f.blob("nan.json", b'{"x":NaN}')
        self.blocked("fresh_physical_admission")

    def test_exponent_overflow_is_rejected(self):
        self.f.index["admission"] = self.f.blob("overflow.json", b'{"x":1e999}')
        self.blocked("fresh_physical_admission")

    def test_huge_integer_json_is_normalized_to_blocker(self):
        self.f.index["admission"] = self.f.blob("huge-int.json", b'{"x":' + b'9' * 6000 + b'}')
        self.blocked("fresh_physical_admission")

    def test_excessively_nested_json_is_normalized_to_blocker(self):
        self.f.index["admission"] = self.f.blob("deep.json", b'{"x":' + b'[' * 20000 + b'0' + b']' * 20000 + b'}')
        self.blocked("fresh_physical_admission")

    def test_timezone_conversion_overflow_is_normalized_to_blocker(self):
        self.f.admission["observed_at"] = "0001-01-01T00:00:00+14:00"
        self.f.sync()
        self.blocked("fresh_physical_admission")

    def test_traversal_is_rejected(self):
        self.f.index["admission"]["path"] = "../outside.json"
        self.blocked("fresh_physical_admission")

    def test_absolute_path_is_rejected(self):
        self.f.index["admission"]["path"] = "/outside.json"
        self.blocked("fresh_physical_admission")

    def test_windows_drive_path_is_rejected(self):
        self.f.index["admission"]["path"] = "C:/outside.json"
        self.blocked("fresh_physical_admission")

    def test_nul_path_is_normalized_to_blocker(self):
        self.f.index["admission"]["path"] = "null\0path.json"
        self.blocked("fresh_physical_admission")

    def test_symlink_is_rejected(self):
        os.symlink(self.root / "admission.json", self.root / "link.json")
        self.f.index["admission"]["path"] = "link.json"
        self.blocked("fresh_physical_admission")

    def test_boolean_size_is_rejected(self):
        self.f.index["admission"]["size_bytes"] = True
        self.blocked("fresh_physical_admission")

    def test_invalid_freshness_policy_is_rejected(self):
        self.f.index["policy"]["max_admission_age_seconds"] = 999999
        self.blocked("policy")

    def test_change_during_read_is_detected(self):
        ref = self.f.blob("changing", b"0123456789")
        original_read = os.read
        modified = False
        def altered_read(fd, count):
            nonlocal modified
            data = original_read(fd, count)
            if data and not modified:
                modified = True
                (self.root / "changing").write_bytes(b"ABCDEFGHIJ")
            return data
        with mock.patch.object(gate.os, "read", side_effect=altered_read):
            with self.assertRaises(gate.EvidenceError):
                gate.checked_ref(self.root, ref)


if __name__ == "__main__":
    unittest.main()
