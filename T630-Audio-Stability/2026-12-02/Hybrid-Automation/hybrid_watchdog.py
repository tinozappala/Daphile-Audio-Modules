"""Read-only local health monitor. No model or restart."""
import argparse
import datetime as dt
import json
from pathlib import Path
from controller import atomic, locked, now, read_json, safe

def assess(state, config, metadata, consolidation, at):
    reasons = []
    def age(value):
        try:
            t = dt.datetime.fromisoformat(value)
            if t.tzinfo is None:
                return None
            return (at - t).total_seconds()
        except (ValueError, TypeError):
            return None
    active = state.get("active_job")
    if active:
        entry = state.get("jobs", {}).get(active, {})
        seconds = age(entry.get("started_at"))
        if seconds is None or seconds > config["max_job_seconds"] + 300:
            reasons.append("ACTIVE_JOB_RECONCILIATION_CHECK")
    else:
        seconds = age(state.get("last_scheduler_check_at"))
        if seconds is None or seconds > 25 * 60:
            reasons.append("DISPATCH_HEARTBEAT_STALE")
    unresolved = sorted(k for k, v in state.get("jobs", {}).items()
                        if v.get("status") == "RECONCILIATION_REQUIRED"
                        and not v.get("reconciliation_receipt"))
    if unresolved:
        reasons.append("OFFLINE_RESULT_RECONCILIATION_REQUIRED")
    seconds = age(metadata.get("slot_utc"))
    if seconds is None or seconds > 35 * 60:
        reasons.append("CONTINUITY_STALE_OR_UNOBSERVED")
    seconds = age(consolidation.get("at"))
    if consolidation.get("status") == "ERROR":
        reasons.append("CONSOLIDATION_ERROR")
    elif seconds is None or seconds > 130 * 60:
        reasons.append("CONSOLIDATION_STALE_OR_UNOBSERVED")
    return {"status": "ATTENTION" if reasons else "LOCAL_HEALTH_OK", "reasons": reasons,
            "active_job": active, "unresolved_jobs": unresolved, "model": config.get("model"),
            "reasoning_effort": config.get("reasoning_effort"), "model_invoked": False,
            "automatic_restart": False, "web_chat_observation": "NOT_OBSERVED"}

def run(root):
    root = safe(root)
    with locked(root / "hybrid_watchdog.lock") as own:
        if not own:
            return {"status": "WATCHDOG_BUSY", "model_invoked": False}
        try:
            cfg = read_json(root / "config.json")
            state = read_json(root / "STATE.json")
            meta = read_json(root / "continuity/LATEST.json") if (root / "continuity/LATEST.json").exists() else {}
            cons = read_json(root / "CONSOLIDATION_STATUS.json") if (root / "CONSOLIDATION_STATUS.json").exists() else {}
            result = assess(state, cfg, meta, cons, dt.datetime.now(dt.timezone.utc))
        except Exception as exc:
            result = {"status": "WATCHDOG_ERROR", "error": type(exc).__name__ + ": " + str(exc),
                      "model_invoked": False, "automatic_restart": False}
        result["at"] = now()
        previous = read_json(root / "WATCHDOG_STATUS.json") if (root / "WATCHDOG_STATUS.json").exists() else {}
        atomic(root / "WATCHDOG_STATUS.json", result)
        if (previous.get("status"), previous.get("reasons"), previous.get("unresolved_jobs")) != (result.get("status"), result.get("reasons"), result.get("unresolved_jobs")):
            atomic(root / "WATCHDOG_LAST_CHANGE.json", result)
        return result

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    args = p.parse_args()
    result = run(Path(args.root))
    print(json.dumps(result, ensure_ascii=True))
    raise SystemExit(1 if result.get("status") == "WATCHDOG_ERROR" else 0)
