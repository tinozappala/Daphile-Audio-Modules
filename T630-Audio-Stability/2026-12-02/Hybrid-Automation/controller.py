"""Finite local Codex jobs. Polling and checkpointing never invoke a model.

Only explicitly queued offline development jobs may start. A model result is
always pending integration review, never a hardware or product qualification.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time

UTC = dt.timezone.utc
ID = re.compile(r"[A-Z][A-Z0-9_]{2,100}\Z")
APPENDIX_MARKER = b"ISTRUZIONI OPERATIVE PER SVILUPPO E INTEGRAZIONE SOFTWARE"
APPENDIX_SHA = "c4ec9099e72fae6b46de2ed17d287b46c28465c1d90a114f34b8e3dd97c7c3b3"


def now():
    return dt.datetime.now(UTC).isoformat()


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def safe(path, *, missing=False):
    raw_path = Path(path)
    require(".." not in raw_path.parts, "parent traversal refused")
    path = raw_path.absolute()
    for ancestor in reversed((path, *path.parents)):
        try:
            info = ancestor.lstat()
        except FileNotFoundError:
            if missing:
                continue
            raise
        require(not stat.S_ISLNK(info.st_mode), "symlink refused")
        require(not getattr(info, "st_file_attributes", 0) & 0x400, "reparse point refused")
    return path


def child(root, relative, *, missing=False):
    require(isinstance(relative, str) and relative and "\\" not in relative, "invalid relative path")
    p = Path(relative)
    require(not p.is_absolute() and not p.drive and ":" not in relative and ".." not in p.parts, "path escape")
    return safe(safe(root) / p, missing=missing)


def read_json(path):
    path = safe(path)
    require(path.stat().st_size <= 4 * 1024 * 1024, "oversize JSON")
    return json.loads(path.read_bytes())


def atomic(path, value):
    path = safe(path, missing=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = safe(path.with_name(path.name + ".tmp-" + str(os.getpid())), missing=True)
    raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode() + b"\n"
    with temp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


@contextlib.contextmanager
def locked(path):
    path = safe(path, missing=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if stream.seek(0, 2) == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError):
            yield False
            return
        try:
            yield True
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


class OwnedWindowsJob:
    """The offline CLI tree is killed if its owning controller disappears."""
    def __init__(self):
        require(os.name == "nt", "production controller requires Windows")
        import ctypes as c
        from ctypes import wintypes as w
        self.c = c
        self.k = c.WinDLL("kernel32", use_last_error=True)
        class Basic(c.Structure):
            _fields_ = [("user_process", c.c_longlong), ("user_job", c.c_longlong),
                        ("flags", w.DWORD), ("minimum", c.c_size_t), ("maximum", c.c_size_t),
                        ("process_count", w.DWORD), ("affinity", c.c_size_t),
                        ("priority", w.DWORD), ("scheduling", w.DWORD)]
        class IO(c.Structure):
            _fields_ = [(name, c.c_ulonglong) for name in ("ro", "wo", "oo", "rb", "wb", "ob")]
        class Extended(c.Structure):
            _fields_ = [("basic", Basic), ("io", IO), ("process_memory", c.c_size_t),
                        ("job_memory", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]
        self.k.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
        self.k.CreateJobObjectW.restype = w.HANDLE
        self.k.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
        self.k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        self.k.CloseHandle.argtypes = [w.HANDLE]
        self.handle = self.k.CreateJobObjectW(None, None)
        require(self.handle, "cannot create owned process job")
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.k.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits)):
            self.close()
            raise OSError(c.get_last_error(), "cannot configure owned process job")

    def assign(self, process):
        require(self.k.AssignProcessToJobObject(self.handle, int(process._handle)), "cannot contain CLI process")

    def terminate(self):
        require(self.k.TerminateJobObject(self.handle, 124), "cannot terminate owned CLI job")

    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle)
            self.handle = None


def lease_active(current, at=None):
    owner = current.get("interactive_owner", {})
    if not owner.get("active"):
        return False
    until = owner.get("lease_until_utc")
    if not until:
        return True
    expiry = dt.datetime.fromisoformat(until)
    require(expiry.tzinfo is not None, "lease timestamp must have timezone")
    return expiry > (at or dt.datetime.now(UTC))


def load_state(root):
    path = root / "STATE.json"
    if path.exists():
        state = read_json(path)
        require(state.get("schema") == "daphile-hybrid-state-v1", "state schema mismatch")
        return state
    return {"schema": "daphile-hybrid-state-v1", "jobs": {}, "ai_starts": [],
            "last_verified_progress_at": None, "active_job": None}


def select_job(root, config, state, current, at=None):
    at = at or dt.datetime.now(UTC)
    if state.get("active_job"):
        return None, "RECONCILIATION_REQUIRED"
    starts = [x for x in state["ai_starts"] if dt.datetime.fromisoformat(x["at"]) > at - dt.timedelta(hours=24)]
    if len(starts) >= config["max_ai_starts_per_24h"]:
        return None, "AI_START_BUDGET_REACHED"
    for path in sorted((root / "queue").glob("*.json")):
        descriptor = read_json(path)
        jid = descriptor.get("id", "")
        require(ID.fullmatch(jid), "invalid job id")
        if jid in state["jobs"]:
            continue  # terminal, incomplete and interrupted work never silently replays
        require(descriptor.get("kind") in ("qualification", "development"), "unsupported job kind")
        if descriptor["kind"] == "development" and not config.get("enabled"):
            continue
        if descriptor["kind"] == "qualification" and not config.get("qualification_enabled"):
            continue
        if lease_active(current, at) and descriptor["kind"] != "qualification":
            return None, "INTERACTIVE_OWNER_ACTIVE"
        if any(state["jobs"].get(x, {}).get("status") != "READY_FOR_REVIEW" for x in descriptor.get("dependencies", [])):
            continue
        if any(not str(state["jobs"].get(x, {}).get("integration_state", "")).startswith("VERIFIED_")
               for x in descriptor.get("verified_dependencies", [])):
            continue
        require(descriptor.get("offline_only") is True, "only offline code work admitted")
        require(30 <= descriptor.get("max_seconds", 0) <= config["max_job_seconds"], "invalid job time budget")
        descriptor["descriptor_sha256"] = sha_bytes(path.read_bytes())
        return descriptor, "READY"
    return None, "NO_NEW_WORK"


def prepare_workspace(root, config, descriptor, current):
    workspace = child(root, "workspaces/" + descriptor["id"], missing=True)
    require(not workspace.exists(), "workspace already exists; reconcile instead of replay")
    workspace.mkdir(parents=True)
    source = safe(config["source_prompt"]).read_bytes()
    index = source.find(APPENDIX_MARKER)
    require(index >= 0 and sha_bytes(source[index:]) == APPENDIX_SHA, "mandatory appendix changed")
    instructions = (
        "# Daphile offline worker\n\n"
        "Work only inside this workspace. The parent owns dispatch and integration. "
        "Do not access hardware, SSH, network devices, accounts, browser UI, credentials, E:, "
        "music or NAS. No package installation, VM, build image, physical playback, product "
        "installation, live executable byte/hash work or observer affinity. "
        "Do not modify inputs, AGENTS.md, CURRENT_INPUT.json or RESPONSE_SCHEMA.json. "
        "Do not launch background jobs or subagents. Run only bounded offline tests. "
        "Do not change policy/configuration outside this workspace. A restriction or approval "
        "requirement is a blocked result, never permission to bypass it. "
        "Return tested artifacts for review; do not claim installed or physically measured.\n\n"
    ).encode() + source[index:]
    (workspace / "AGENTS.md").write_bytes(instructions)
    atomic(workspace / "CURRENT_INPUT.json", current)
    schema = {"type": "object", "properties": {
        "job_id": {"type": "string"}, "status": {"type": "string", "enum": ["ready_for_review", "blocked"]},
        "summary": {"type": "string"}, "artifacts": {"type": "array", "items": {"type": "string"}},
        "tests": {"type": "array", "items": {"type": "string"}}, "limitations": {"type": "array", "items": {"type": "string"}}
    }, "required": ["job_id", "status", "summary", "artifacts", "tests", "limitations"], "additionalProperties": False}
    atomic(workspace / "RESPONSE_SCHEMA.json", schema)
    for entry in descriptor.get("inputs", []):
        source_path = safe(entry["source"])
        require(any(source_path.is_relative_to(Path(x)) for x in config["input_roots"]), "input outside allowlist")
        require(source_path.stat().st_size <= 2 * 1024 * 1024, "input too large")
        raw = source_path.read_bytes()
        require(sha_bytes(raw) == entry["sha256"], "input pin mismatch")
        dest = child(workspace, "inputs/" + entry["relative"], missing=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    frozen = {}
    for p in workspace.rglob("*"):
        if p.is_file():
            safe(p)
            frozen[p.relative_to(workspace).as_posix()] = sha_bytes(p.read_bytes())
    return workspace, frozen


def command(config, descriptor, workspace):
    require(config.get("model") == "gpt-6.2-sol" and config.get("reasoning_effort") == "high", "Daphile Codex model policy")
    argv = [config["codex_executable"], "exec", "--cd", str(workspace), "--sandbox", "workspace-write",
            "--skip-git-repo-check", "--json", "--color", "never", "--model", config["model"],
            "-c", 'model_reasoning_effort="' + config["reasoning_effort"] + '"',
            "-c", 'web_search="disabled"', "-c", 'approval_policy="never"',
            "--output-schema", str(workspace / "RESPONSE_SCHEMA.json"),
            "--output-last-message", str(workspace / "MODEL_RESULT.json")]
    for name in config.get("disable_mcp_servers", []):
        require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "invalid MCP name")
        argv.extend(["-c", "mcp_servers." + name + ".enabled=false"])
    argv.append("-")
    return argv


def inspect_result(workspace, descriptor, frozen, exit_code, usage, thread_id, timed_out):
    unchanged = all(safe(workspace / rel).is_file() and sha_bytes((workspace / rel).read_bytes()) == digest
                    for rel, digest in frozen.items())
    result = {"job_id": descriptor["id"], "at": now(), "exit_code": exit_code, "timed_out": timed_out,
              "session_id": thread_id, "usage": usage, "inputs_unchanged": unchanged,
              "status": "NEEDS_REVIEW", "scope": "offline CLI only; no installation or physical test",
              "model_result": None, "artifacts": []}
    if timed_out or exit_code != 0 or not unchanged:
        result["status"] = "INCOMPLETE_NO_REPLAY"
        return result
    output = read_json(workspace / "MODEL_RESULT.json")
    require(output.get("job_id") == descriptor["id"], "wrong response job id")
    require(output.get("status") in ("ready_for_review", "blocked"), "invalid response status")
    require(isinstance(output.get("artifacts"), list), "missing artifacts")
    protected = {Path(x).as_posix().casefold() for x in frozen}
    protected.update(("model_result.json", "events.jsonl", "stderr.txt", "run_receipt.json"))
    seen = set()
    for rel in output["artifacts"]:
        path = child(workspace, rel)
        canonical = path.relative_to(workspace).as_posix().casefold()
        require(path.is_file() and path.stat().st_size <= 4 * 1024 * 1024, "artifact type/size")
        require(canonical not in protected and canonical not in seen, "not a new deliverable")
        seen.add(canonical)
        result["artifacts"].append({"relative": rel, "bytes": path.stat().st_size, "sha256": sha_bytes(path.read_bytes())})
    require(all(x in output["artifacts"] for x in descriptor.get("expected_outputs", []))
            or output["status"] == "blocked", "required deliverable missing")
    result["model_result"] = output
    result["status"] = "READY_FOR_REVIEW" if output["status"] == "ready_for_review" else "BLOCKED"
    return result


def job_prompt(descriptor):
    outputs = descriptor.get("expected_outputs", [])
    require(isinstance(outputs, list) and all(isinstance(x, str) and x for x in outputs),
            "invalid expected outputs")
    return ("Job ID: " + descriptor["id"] + "\n" + descriptor["prompt"] +
            "\nRead AGENTS.md first. Return the required JSON, using this exact job_id."
            "\nEXACT REQUIRED OUTPUT FILES (case and extension matter; create these exact paths,"
            " not alternative names, and use the same strings in the artifacts array): " +
            json.dumps(outputs, ensure_ascii=True) +
            "\nBefore returning, verify each named deliverable exists. If unable, report blocked;"
            " do not launch another job or silently rename inputs.")


def run_job(root, config, descriptor, current, state):
    jid = descriptor["id"]
    try:
        workspace, frozen = prepare_workspace(root, config, descriptor, current)
    except Exception as exc:
        # A partial staging directory is evidence to retain, not a reason to
        # repeat the same failing admission every tick.
        result = {"job_id": jid, "at": now(), "status": "STAGING_BLOCKED_NO_REPLAY",
                  "error": str(exc), "model_invoked": False, "usage": None}
        state["jobs"][jid] = result.copy()
        atomic(root / "blocked" / (jid + ".json"), result)
        atomic(root / "STATE.json", state)
        return result
    state["active_job"] = jid
    state["jobs"][jid] = {"status": "STARTING", "started_at": now(), "workspace": str(workspace),
                           "descriptor_sha256": descriptor["descriptor_sha256"], "controller_pid": os.getpid(),
                           "model": config["model"], "reasoning_effort": config["reasoning_effort"]}
    state["ai_starts"].append({"at": now(), "job_id": jid})
    atomic(root / "STATE.json", state)
    owner = OwnedWindowsJob()
    process = None
    timed_out = False
    usage = None
    thread_id = None
    offset = 0
    pending = b""
    started = time.monotonic()
    try:
        with (workspace / "events.jsonl").open("xb", buffering=0) as stdout, (workspace / "stderr.txt").open("xb", buffering=0) as stderr:
            # The trusted bootstrap waits for stdin. No model or descendants start
            # until assignment to the owning Job has succeeded.
            process = subprocess.Popen([sys.executable, "-B", str(Path(__file__).absolute()), "_child"],
                                       stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
                                       cwd=workspace, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            owner.assign(process)
            state["jobs"][jid].update(status="RUNNING", owned_bootstrap_pid=process.pid)
            prompt = job_prompt(descriptor)
            plan = {"argv": command(config, descriptor, workspace), "prompt": prompt}
            process.stdin.write(json.dumps(plan, ensure_ascii=True).encode() + b"\n")
            process.stdin.close()
            exit_seen = False
            while True:
                require((workspace / "events.jsonl").stat().st_size <= 32 * 1024 * 1024, "event log size budget")
                require((workspace / "stderr.txt").stat().st_size <= 8 * 1024 * 1024, "error log size budget")
                with (workspace / "events.jsonl").open("rb") as events:
                    events.seek(offset)
                    chunk = events.read(8 * 1024 * 1024)
                    offset += len(chunk)
                pending += chunk
                require(len(pending) <= 16 * 1024 * 1024, "event line too large")
                lines = pending.split(b"\n")
                pending = lines.pop()
                for line in lines:
                    if not line.strip():
                        continue
                    event = json.loads(line)
                    state["last_agent_event_at"] = now()
                    state["last_agent_event_type"] = event.get("type")
                    if event.get("type") == "thread.started":
                        thread_id = event.get("thread_id")
                    if event.get("type") == "turn.completed":
                        usage = event.get("usage")
                state["jobs"][jid]["session_id"] = thread_id
                state["last_scheduler_check_at"] = now()
                atomic(root / "STATE.json", state)
                if exit_seen and not chunk:
                    break
                if process.poll() is not None:
                    exit_seen = True
                    continue  # drain final events emitted immediately before exit
                if time.monotonic() - started > descriptor["max_seconds"]:
                    timed_out = True
                    owner.terminate()
                    process.wait(timeout=20)
                    continue
                time.sleep(2)
        # Closing the job also removes any offline descendants that outlived Codex.
        owner.close()
        result = inspect_result(workspace, descriptor, frozen, process.returncode, usage, thread_id, timed_out)
    except Exception as exc:
        if process is not None and process.poll() is None:
            try:
                owner.terminate()
                process.wait(timeout=20)
            except Exception:
                process.terminate()
        result = {"job_id": jid, "at": now(), "status": "RECONCILIATION_REQUIRED", "error": str(exc),
                  "session_id": thread_id, "usage": usage, "automatic_retry": False}
    finally:
        owner.close()
    result.update(model=config["model"], reasoning_effort=config["reasoning_effort"])
    atomic(workspace / "RUN_RECEIPT.json", result)
    state["jobs"][jid].update(status=result["status"], finished_at=now(), receipt=str(workspace / "RUN_RECEIPT.json"),
                              usage=usage, session_id=thread_id)
    state["active_job"] = None
    state["last_observed_completion_at"] = now()
    # Model claims do not advance last_verified_progress_at. The integrating reviewer does.
    atomic(root / "STATE.json", state)
    return result


def tick(root, config):
    with locked(root / "controller.lock") as own:
        if not own:
            return {"status": "CONTROLLER_ALREADY_ACTIVE"}
        state = load_state(root)
        current = read_json(config["current_path"])
        descriptor, reason = select_job(root, config, state, current)
        state["last_scheduler_check_at"] = now()
        state["last_dispatch_decision"] = reason
        atomic(root / "STATE.json", state)
        if descriptor is None:
            return {"status": reason, "model_invoked": False}
        require(shutil.disk_usage(root).free >= config["min_free_bytes"], "local disk reserve")
        module_path = safe(config["shared_runner"])
        spec = importlib.util.spec_from_file_location("hybrid_shared_runner", module_path)
        legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(legacy)
        legacy.TASK = config["task_name"]
        with legacy.locked() as shared:
            if not shared:
                return {"status": "PROJECT_LOCK_BUSY", "model_invoked": False}
            busy = legacy.active_other()
            if busy["processes"] or busy["tasks"]:
                return {"status": "OTHER_PROJECT_WORK_ACTIVE", "busy": busy, "model_invoked": False}
            current = read_json(config["current_path"])
            if descriptor["kind"] != "qualification" and lease_active(current):
                return {"status": "INTERACTIVE_OWNER_ACTIVE", "model_invoked": False}
            return run_job(root, config, descriptor, current, state)


def main():
    if sys.argv[1:] == ["_child"]:
        # Only launched by this controller; it inherits the Windows Job before
        # receiving this plan. Keep the bootstrap free of any model decisions.
        plan = json.loads(sys.stdin.buffer.readline())
        completed = subprocess.run(plan["argv"], input=plan["prompt"].encode())
        raise SystemExit(completed.returncode)
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("tick", "checkpoint"))
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    config_path = safe(args.config)
    config = read_json(config_path)
    root = safe(config_path.parent)
    if args.mode == "checkpoint":
        from continuity import generate
        with locked(root / "checkpoint.lock") as own:
            result = generate(root, Path(config["current_path"]), Path(config["source_prompt"])) if own else {"status": "CHECKPOINT_BUSY"}
    else:
        result = tick(root, config)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
