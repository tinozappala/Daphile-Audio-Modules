#!/usr/bin/env python3
"""Offline consistency gate for Daphile B08/Native promotion evidence.

This program performs no deployment, backup, SSH, playback or device operation.
JSON fields are claims: hashes establish byte consistency, not authenticity.
A successful evaluation still requires an independent physical evidence review.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

SCHEMA = "daphile-promotion-evidence-v1"
REQUIRED_ASSETS = frozenset({
    "boot_primary", "boot_fallback", "module", "approvals", "catalog",
    "settings", "profile", "queue", "dac_config",
})
REQUIRED_RESTORES = frozenset({"boot", "module", "approvals", "catalog", "settings", "profile", "queue", "dac_config"})
SHA = re.compile(r"[0-9a-f]{64}\Z")
JSON_LIMIT = 4 * 1024 * 1024
PAYLOAD_LIMIT = 4 * 1024 * 1024 * 1024


class EvidenceError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise EvidenceError(reason)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def reject_constant(_):
    raise EvidenceError("non-finite JSON number")


def finite_float(value):
    number = float(value)
    require(math.isfinite(number), "non-finite JSON number")
    return number


def decode_json(raw):
    try:
        value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant, parse_float=finite_float)
    except EvidenceError:
        raise
    except (ValueError, RecursionError, OverflowError) as exc:
        raise EvidenceError("invalid JSON") from exc
    require(isinstance(value, dict), "JSON root must be an object")
    return value


def timestamp(value):
    require(isinstance(value, str), "timestamp missing")
    try:
        result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(result.tzinfo is not None, "timestamp must have a timezone")
        return result.astimezone(dt.timezone.utc)
    except EvidenceError:
        raise
    except (ValueError, OverflowError) as exc:
        raise EvidenceError("invalid timestamp") from exc


def digest(value):
    require(isinstance(value, str) and SHA.fullmatch(value) is not None, "invalid SHA-256")
    return value


def stable_read(root, relative, limit):
    """Reject traversal/symlinks and detect ordinary concurrent modification.

    The evidence directory is a trusted, quiescent local working directory.
    This is not a defence against a hostile concurrent filesystem administrator.
    """
    require(isinstance(relative, str) and relative and "\\" not in relative and ":" not in relative and "\0" not in relative, "invalid relative evidence path")
    parts = PurePosixPath(relative)
    require(not parts.is_absolute() and all(p not in ("", ".", "..") for p in relative.split("/")), "evidence path escapes root")
    path = root
    for part in parts.parts:
        path = path / part
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode), "symlink evidence forbidden")
    require(stat.S_ISREG(info.st_mode), "evidence must be a regular file")
    require(info.st_size <= limit, "evidence exceeds size limit")
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        first = os.fstat(fd)
        require(stat.S_ISREG(first.st_mode) and first.st_size <= limit, "opened evidence is not regular/bounded")
        require((first.st_dev, first.st_ino) == (info.st_dev, info.st_ino), "evidence replaced while opening")
        hasher = hashlib.sha256()
        pieces = [] if limit == JSON_LIMIT else None
        count = 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            count += len(block)
            require(count <= limit, "evidence grew beyond size limit")
            hasher.update(block)
            if pieces is not None:
                pieces.append(block)
        last = os.fstat(fd)
        current = path.stat(follow_symlinks=False)
        before_key = (first.st_dev, first.st_ino, first.st_size, first.st_mtime_ns, first.st_ctime_ns)
        require(before_key == (last.st_dev, last.st_ino, last.st_size, last.st_mtime_ns, last.st_ctime_ns), "evidence changed during read")
        require(before_key == (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns), "evidence replaced during read")
        require(count == first.st_size, "evidence length changed")
        return hasher.hexdigest(), count, b"".join(pieces) if pieces is not None else None
    finally:
        os.close(fd)


def checked_ref(root, ref, *, json_file=False):
    require(isinstance(ref, dict), "evidence reference missing")
    expected = digest(ref.get("sha256"))
    expected_size = ref.get("size_bytes")
    require(type(expected_size) is int and expected_size >= 0, "evidence size missing")
    actual, size, raw = stable_read(root, ref.get("path"), JSON_LIMIT if json_file else PAYLOAD_LIMIT)
    require(actual == expected and size == expected_size, "evidence hash/size mismatch")
    return decode_json(raw) if json_file else (actual, size)


def release(value):
    require(isinstance(value, dict), "release missing")
    for key in ("firmware", "module_version", "kernel"):
        require(isinstance(value.get(key), str) and value[key], "release field missing: " + key)
    digest(value.get("module_sha256"))
    return {key: value[key] for key in ("firmware", "module_version", "module_sha256", "kernel")}


def assets(value):
    require(isinstance(value, dict) and REQUIRED_ASSETS <= value.keys(), "critical asset coverage incomplete")
    result = {}
    for role, item in value.items():
        require(isinstance(item, dict), "asset descriptor missing")
        require(type(item.get("size_bytes")) is int and item["size_bytes"] > 0, "asset size missing")
        result[role] = {"sha256": digest(item.get("sha256")), "size_bytes": item["size_bytes"]}
    return result


def generation(value):
    require(isinstance(value, dict), "generation missing")
    for key in ("boot_id", "worker_start"):
        require(isinstance(value.get(key), str) and value[key], "generation field missing: " + key)
    return value["boot_id"], value["worker_start"]


def phase_contents(record):
    observed_release = release(record.get("release"))
    observed_assets = assets(record.get("assets"))
    require(observed_assets["module"]["sha256"] == observed_release["module_sha256"], "phase module content contradicts its release")
    return observed_release, observed_assets


def physical_record(record, device):
    require(record.get("schema") == SCHEMA, "record schema mismatch")
    require(record.get("scope") == "physical", "physical evidence required; fixture/VM evidence cannot qualify")
    require(record.get("device_id") == device, "physical device mismatch")


def evaluate(root, index, now=None):
    """Return all top-level blockers; never grants permission to install.

    Cross-boot rollback is intentional. The post-return generation must differ
    from the pre-return generation and match the fresh admission generation.
    Configuration and release contents, not boot IDs, establish restoration.
    """
    time_source = "system-clock" if now is None else "explicit-replay"
    now = now or dt.datetime.now(dt.timezone.utc)
    now = timestamp(now.isoformat())
    blockers, checked = [], []
    outcome = {
        "schema": SCHEMA,
        "status": "NOT_READY",
        "authorized_to_install": False,
        "eligible_for_independent_physical_review": False,
        "qualification_scope": "offline-evidence-consistency-only",
        "candidate_qualified": False,
        "evaluated_at_utc": now.isoformat(),
        "time_source": time_source,
        "checked": checked,
        "blockers": blockers,
        "limits": [
            "Offline consistency check only; no physical action was performed.",
            "Hashes bind bytes, not the truth or authenticity of JSON claims.",
            "Fixture/VM successes do not establish physical rollback or installed-worker performance.",
            "Passing this gate does not override permissions, operator review or fresh physical preconditions.",
        ],
    }
    try:
        require(index.get("schema") == SCHEMA, "index schema mismatch")
        policy = index.get("policy")
        require(isinstance(policy, dict), "policy missing")
        device = policy.get("device_id")
        require(isinstance(device, str) and device, "device policy missing")
        baseline = release(policy.get("baseline"))
        candidate = release(policy.get("candidate"))
        require(candidate != baseline, "candidate equals baseline")
        candidate_kind = policy.get("candidate_kind")
        require(candidate_kind in ("B08", "NATIVE"), "unknown candidate kind")
        require(policy.get("rollback_purpose") == "rollback-mechanism-rehearsal", "only an explicit rollback mechanism rehearsal is supported")
        outcome["rollback_purpose"] = policy["rollback_purpose"]
        admission_age = policy.get("max_admission_age_seconds")
        backup_age = policy.get("max_backup_age_seconds")
        require(type(admission_age) is int and 0 < admission_age <= 900, "invalid admission freshness policy")
        require(type(backup_age) is int and 0 < backup_age <= 86400, "invalid backup freshness policy")
    except EvidenceError as exc:
        blockers.append({"stage": "policy", "reason": str(exc)})
        return outcome

    def stage(name, callback):
        try:
            value = callback()
            checked.append(name)
            return value
        except (EvidenceError, OSError, TypeError, KeyError) as exc:
            # Do not expose host paths, private device identifiers or contents.
            reason = str(exc) if isinstance(exc, EvidenceError) else "evidence unavailable or structurally invalid"
            blockers.append({"stage": name, "reason": reason})
            return None

    def load_admission():
        record = checked_ref(root, index.get("admission"), json_file=True)
        physical_record(record, device)
        age = (now - timestamp(record.get("observed_at"))).total_seconds()
        require(0 <= age <= admission_age, "admission is stale or future-dated")
        observed_release, _ = phase_contents(record)
        require(observed_release == baseline, "admission baseline differs")
        generation(record.get("generation"))
        require(record.get("scan_running") is False, "scanner not confirmed idle")
        require(record.get("conflicting_jobs") == [] and isinstance(record.get("conflicting_jobs"), list), "conflicting jobs not excluded")
        require(record.get("recovery_required") is False, "recovery state not clear")
        require(record.get("telemetry_failures") == 0 and type(record.get("telemetry_failures")) is int, "telemetry failures not clear")
        return record

    admission = stage("fresh_physical_admission", load_admission)

    def load_candidate():
        manifest = checked_ref(root, index.get("candidate_manifest"), json_file=True)
        require(manifest.get("schema") == SCHEMA, "candidate manifest schema mismatch")
        require(release(manifest.get("release")) == candidate, "candidate manifest release differs")
        entries = manifest.get("artifacts")
        require(isinstance(entries, dict) and "module" in entries and "image" in entries, "candidate artifacts incomplete")
        for ref in entries.values():
            checked_ref(root, ref)
            require(ref["size_bytes"] > 0, "candidate artifact is empty")
        require(entries["module"]["sha256"] == candidate["module_sha256"], "candidate module is not pinned release")
        return manifest

    stage("candidate_artifact_bytes", load_candidate)

    def load_backup():
        record = checked_ref(root, index.get("backup"), json_file=True)
        physical_record(record, device)
        age = (now - timestamp(record.get("captured_at"))).total_seconds()
        require(0 <= age <= backup_age, "backup is stale or future-dated")
        require(release(record.get("release")) == baseline, "backup baseline differs")
        generation(record.get("generation"))
        require(record.get("capture_quiescent") is True, "backup capture not verified quiescent")
        manifest = checked_ref(root, record.get("manifest"), json_file=True)
        require(manifest.get("schema") == SCHEMA, "backup manifest schema mismatch")
        entries = manifest.get("assets")
        observed_assets = assets(entries)
        for ref in entries.values():
            checked_ref(root, ref)
        require(observed_assets["module"]["sha256"] == baseline["module_sha256"], "backup module is not pinned baseline")
        require(admission is not None, "fresh admission missing for backup comparison")
        require(observed_assets == assets(admission["assets"]), "backup content differs from current critical assets")
        # A restore can legitimately cross a boot. A matching snapshot is
        # checked by its complete asset manifest; no same-boot shortcut exists.
        return record, observed_assets

    backup = stage("fresh_backup_bytes", load_backup)

    def load_rollback():
        record = checked_ref(root, index.get("rollback"), json_file=True)
        physical_record(record, device)
        require(record.get("purpose") == policy["rollback_purpose"], "rollback purpose differs from mechanism rehearsal policy")
        require(record.get("method") == "boot-and-data-restore", "boot-only fallback is not a DATA rollback")
        require(record.get("result") == "PASS", "physical rollback did not pass")
        restored = record.get("restored_components")
        require(isinstance(restored, list) and all(isinstance(x, str) for x in restored), "restore coverage missing")
        require(REQUIRED_RESTORES <= set(restored), "rollback component coverage incomplete")
        before, trial, after = record.get("before"), record.get("trial"), record.get("after")
        require(all(isinstance(x, dict) for x in (before, trial, after)), "rollback observations missing")
        times = [timestamp(x.get("observed_at")) for x in (before, trial, after)]
        require(times[0] < times[1] < times[2] <= now, "rollback chronology invalid")
        before_generation, trial_generation, after_generation = [generation(x.get("generation")) for x in (before, trial, after)]
        require(before_generation[0] != after_generation[0], "rollback return must have a new boot generation")
        require(trial_generation != after_generation, "trial and returned generation must differ")
        before_release, original_assets = phase_contents(before)
        trial_release, trial_assets = phase_contents(trial)
        after_release, returned_assets = phase_contents(after)
        require(before_release == baseline and after_release == baseline, "rollback did not restore baseline release")
        if candidate_kind == "B08":
            require(trial_release["module_sha256"] != baseline["module_sha256"], "rollback did not exercise a different DATA module")
        else:
            require(trial_generation[0] != before_generation[0] and trial_generation[0] != after_generation[0], "Native mechanism rehearsal requires an actual distinct trial boot")
            require((trial_release["firmware"], trial_release["kernel"]) != (baseline["firmware"], baseline["kernel"]), "Native trial has no distinct running firmware/kernel observation")
            require(trial_assets["boot_primary"] != original_assets["boot_primary"], "Native rollback did not exercise a different primary image")
        require(returned_assets == original_assets, "rollback critical contents not restored")
        require(after.get("config_restored") is True and after.get("health_verified") is True, "post-return config/health incomplete")
        # Raw observations must be present and pinned, beyond summary booleans.
        for phase in (before, trial, after):
            checked_ref(root, phase.get("raw_evidence"))
            require(phase["raw_evidence"]["size_bytes"] > 0, "raw physical evidence is empty")
        require(admission is not None and backup is not None, "admission/backup missing for rollback comparison")
        require(after_generation == generation(admission["generation"]), "rollback return is not the freshly admitted generation")
        require(times[2] <= timestamp(admission["observed_at"]), "admission predates rollback return")
        require(original_assets == assets(admission["assets"]) == backup[1], "rollback, backup and current contents differ")
        return record

    stage("physical_return_evidence", load_rollback)
    if not blockers:
        outcome["status"] = "CONSISTENT_INPUTS_PHYSICAL_REVIEW_REQUIRED"
        outcome["eligible_for_independent_physical_review"] = True
    return outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--index", default="index.json", help="Relative index path beneath evidence directory")
    parser.add_argument("--now", help="Explicit timestamp for reproducible offline replay; never an assertion of current time")
    args = parser.parse_args(argv)
    try:
        root = args.evidence_dir.resolve(strict=True)
        _, _, raw = stable_read(root, args.index, JSON_LIMIT)
        result = evaluate(root, decode_json(raw), timestamp(args.now) if args.now else None)
    except (EvidenceError, OSError) as exc:
        result = {"schema": SCHEMA, "status": "NOT_READY", "authorized_to_install": False,
                  "eligible_for_independent_physical_review": False,
                  "candidate_qualified": False,
                  "qualification_scope": "offline-evidence-consistency-only",
                  "evaluated_at_utc": None, "time_source": "not-evaluated",
                  "blockers": [{"stage": "index", "reason": str(exc) if isinstance(exc, EvidenceError) else "index unavailable"}]}
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["eligible_for_independent_physical_review"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
