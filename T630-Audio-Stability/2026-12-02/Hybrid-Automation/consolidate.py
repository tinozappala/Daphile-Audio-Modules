"""Prepare reviewed source deltas and the latest private continuation prompt.

No model, credentials, network call, installation or publication is performed.
The authenticated publisher reconciles PUBLISH_RECEIPTS before sending bytes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
from pathlib import Path
import zipfile

from controller import atomic, child, locked, now, read_json, require, safe, sha_bytes


def prepare(root):
    root = safe(root)
    with locked(root / "consolidation.lock") as own:
        if not own:
            return {"status": "CONSOLIDATION_ALREADY_ACTIVE", "model_invoked": False}
        selection_path = root / "PUBLISH_SELECTION.json"
        if not selection_path.exists():
            return {"status": "NO_REVIEWED_SELECTION", "model_invoked": False}
        selection = read_json(selection_path)
        require(selection.get("schema") == "daphile-publish-selection-v1", "selection schema")
        files = []
        raw_files = {}
        targets = set()
        for item in selection["public_files"]:
            require(item.get("classification") == "public_original_source_or_documentation", "unreviewed classification")
            path = child(root, item["relative"])
            require(path.is_file() and path.stat().st_size <= 2 * 1024 * 1024, "publication input size/type")
            raw = path.read_bytes()
            require(sha_bytes(raw) == item["sha256"], "changed source requires review: " + item["relative"])
            raw.decode("utf-8")  # The public bundle contains text, never executables or raw binary logs.
            target = item["github_path"]
            require(not target.startswith("/") and ".." not in Path(target).parts and "\\" not in target, "repository path")
            require(target not in targets, "duplicate repository path")
            targets.add(target)
            require(item["relative"] not in raw_files, "duplicate publication input")
            raw_files[item["relative"]] = raw
            files.append({"relative": item["relative"], "github_path": target, "bytes": len(raw), "sha256": sha_bytes(raw)})
        require(files and sum(x["bytes"] for x in files) <= 8 * 1024 * 1024, "publication batch budget")
        fingerprint = sha_bytes(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
        buffer = io.BytesIO()
        manifest = {"schema": "daphile-public-sources-v1", "fingerprint": fingerprint, "files": files,
                    "scope": "Original source and documentation. No firmware, credentials or private runtime state."}
        raw_files["PUBLIC_MANIFEST.json"] = json.dumps(manifest, indent=2).encode() + b"\n"
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, raw in sorted(raw_files.items()):
                info = zipfile.ZipInfo(name, date_time=(2026, 12, 2, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, raw)
        blob = buffer.getvalue()
        out = child(root, "publish/PUBLIC_SOURCES_" + fingerprint[:20] + ".zip", missing=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            require(out.read_bytes() == blob, "immutable archive mismatch")
        else:
            with out.open("xb") as stream:
                stream.write(blob)
        receipts = read_json(root / "PUBLISH_RECEIPTS.json") if (root / "PUBLISH_RECEIPTS.json").exists() else {}
        pending = {"schema": "daphile-publish-pending-v1", "prepared_at": now(), "model_invoked": False,
                   "status": "READY", "targets": selection["targets"],
                   "public": {"fingerprint": fingerprint, "archive_path": str(out), "archive_sha256": sha_bytes(blob),
                              "archive_bytes": len(blob), "files": files,
                              "github_needed": receipts.get("github", {}).get("fingerprint") != fingerprint,
                              "drive_needed": receipts.get("drive_sources", {}).get("fingerprint") != fingerprint},
                   "private_continuity": None}
        latest = root / "continuity/LATEST.json"
        if latest.exists():
            metadata = read_json(latest)
            # LATEST.json is atomically committed after the immutable snapshot.
            # Do not publish the mutable latest text: it can change before upload.
            require(metadata.get("schema") == "daphile.continuity.v1", "continuation schema")
            slot = dt.datetime.fromisoformat(metadata["slot_utc"])
            require(slot.tzinfo is not None, "continuation slot timezone")
            slot = slot.astimezone(dt.timezone.utc)
            require(slot.minute % 15 == 0 and slot.second == 0 and slot.microsecond == 0,
                    "continuation slot alignment")
            rel = "continuity/SNAPSHOT_" + slot.strftime("%Y%m%dT%H%MZ") + "/PROMPT_CONTINUITA_DAPHILE.txt"
            prompt = child(root, rel)
            require(safe(metadata["snapshot_path"]) == prompt, "continuation snapshot path")
            raw = prompt.read_bytes()
            require(sha_bytes(raw) == metadata["prompt_sha256"], "continuation manifest mismatch")
            pending["private_continuity"] = {"path": str(prompt), "sha256": sha_bytes(raw), "bytes": len(raw),
                "slot_utc": metadata["slot_utc"], "classification": "private_drive_only",
                "drive_needed": receipts.get("drive_continuity", {}).get("sha256") != sha_bytes(raw),
                "existing_drive_file_id": receipts.get("drive_continuity", {}).get("file_id")}
        atomic(root / "PUBLISH_PENDING.json", pending)
        return {"status": "READY", "fingerprint": fingerprint, "public_files": len(files),
                "github_needed": pending["public"]["github_needed"], "drive_sources_needed": pending["public"]["drive_needed"],
                "drive_continuity_needed": bool(pending["private_continuity"] and pending["private_continuity"]["drive_needed"]),
                "model_invoked": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    root = safe(Path(args.root))
    try:
        # The checkpoint writer uses this same lock before replacing LATEST.json.
        # A concurrent checkpoint is a deferral, not an error or publication.
        with locked(root / "checkpoint.lock") as own:
            result = prepare(root) if own else {"status": "CHECKPOINT_BUSY", "model_invoked": False}
        atomic(root / "CONSOLIDATION_STATUS.json", {"at": now(), "exit_code": 0, **result})
        print(json.dumps(result, ensure_ascii=True))
    except Exception as exc:
        error = {"at": now(), "status": "ERROR", "exit_code": 1,
                 "error": type(exc).__name__ + ": " + str(exc), "model_invoked": False}
        atomic(root / "CONSOLIDATION_LAST_ERROR.json", error)
        atomic(root / "CONSOLIDATION_STATUS.json", error)
        raise
