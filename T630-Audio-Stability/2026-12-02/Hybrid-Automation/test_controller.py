"""Bounded local controller checks. No Codex, network, or remote processes."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


SPEC = importlib.util.spec_from_file_location("reviewed_controller", Path(__file__).with_name("controller.py"))
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class ControllerDecisions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "queue").mkdir()
        self.at = dt.datetime(2026, 12, 2, 12, tzinfo=dt.timezone.utc)
        self.config = {
            "enabled": True,
            "qualification_enabled": True,
            "max_ai_starts_per_24h": 2,
            "max_job_seconds": 120,
        }
        self.state = {"jobs": {}, "ai_starts": [], "active_job": None}
        self.descriptor = {
            "id": "JOB_ONE", "kind": "development", "offline_only": True,
            "max_seconds": 60, "prompt": "Produce an offline review artifact.",
            "expected_outputs": ["result.txt"],
        }
        self.write_json(self.root / "queue" / "01.json", self.descriptor)

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def select(self, current=None):
        return controller.select_job(self.root, self.config, self.state, current or {}, self.at)

    def test_recorded_jobs_never_replay(self):
        for status in ("STARTING", "RUNNING", "READY_FOR_REVIEW", "INCOMPLETE_NO_REPLAY", "RECONCILIATION_REQUIRED"):
            with self.subTest(status=status):
                self.state["jobs"] = {"JOB_ONE": {"status": status}}
                self.assertEqual(self.select(), (None, "NO_NEW_WORK"))

    def test_partial_staging_failure_is_recorded_without_model_or_replay(self):
        invalid = self.root / "invalid_prompt.txt"
        invalid.write_text("missing mandatory appendix", encoding="utf-8")
        config = {**self.config, "source_prompt": str(invalid)}
        result = controller.run_job(self.root, config, self.descriptor, {}, self.state)
        self.assertEqual(result["status"], "STAGING_BLOCKED_NO_REPLAY")
        self.assertFalse(result["model_invoked"])
        self.assertEqual(self.state["ai_starts"], [])
        self.assertEqual(self.select(), (None, "NO_NEW_WORK"))
        self.assertTrue((self.root / "blocked/JOB_ONE.json").exists())

    def test_unreconciled_active_job_blocks_dispatch(self):
        self.state["active_job"] = "INTERRUPTED_JOB"
        self.assertEqual(self.select(), (None, "RECONCILIATION_REQUIRED"))

    def test_start_budget_and_rolling_window(self):
        self.state["ai_starts"] = [
            {"at": (self.at - dt.timedelta(hours=1)).isoformat()},
            {"at": (self.at - dt.timedelta(hours=23)).isoformat()},
        ]
        self.assertEqual(self.select(), (None, "AI_START_BUDGET_REACHED"))
        self.state["ai_starts"][1]["at"] = (self.at - dt.timedelta(hours=24)).isoformat()
        job, reason = self.select()
        self.assertEqual((job["id"], reason), ("JOB_ONE", "READY"))

    def test_interactive_lease_blocks_only_while_active(self):
        current = {"interactive_owner": {"active": True, "lease_until_utc": (self.at + dt.timedelta(minutes=1)).isoformat()}}
        self.assertEqual(self.select(current), (None, "INTERACTIVE_OWNER_ACTIVE"))
        current["interactive_owner"]["lease_until_utc"] = (self.at - dt.timedelta(seconds=1)).isoformat()
        self.assertEqual(self.select(current)[1], "READY")

    def test_dependencies_require_review_ready_result(self):
        self.descriptor["dependencies"] = ["PRIOR_JOB"]
        self.write_json(self.root / "queue" / "01.json", self.descriptor)
        self.state["jobs"]["PRIOR_JOB"] = {"status": "INCOMPLETE_NO_REPLAY"}
        self.assertEqual(self.select(), (None, "NO_NEW_WORK"))
        self.state["jobs"]["PRIOR_JOB"]["status"] = "READY_FOR_REVIEW"
        self.assertEqual(self.select()[1], "READY")

    def test_input_allowlist_rejects_parent_escape(self):
        allowed = self.root / "allowed"
        allowed.mkdir()
        outside = self.root / "outside.txt"
        outside.write_bytes(b"outside the approved input directory")
        source_prompt = self.root / "source_prompt.txt"
        source_prompt.write_bytes(controller.APPENDIX_MARKER + b"\nTest appendix\n")
        raw = source_prompt.read_bytes()
        self.config.update({
            "source_prompt": str(source_prompt),
            "source_prompt_sha256": controller.sha_bytes(raw),
            "input_roots": [str(allowed)],
        })
        self.descriptor["inputs"] = [{
            "source": str(allowed / ".." / "outside.txt"),
            "relative": "copied.txt", "sha256": controller.sha_bytes(outside.read_bytes()),
        }]
        with mock.patch.object(controller, "APPENDIX_SHA", controller.sha_bytes(raw)):
            with self.assertRaises(RuntimeError):
                controller.prepare_workspace(self.root, self.config, self.descriptor, {})


class ControllerResults(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        (self.workspace / "inputs").mkdir()
        (self.workspace / "inputs" / "source.txt").write_bytes(b"frozen source")
        self.frozen = {"inputs/source.txt": controller.sha_bytes(b"frozen source")}
        self.descriptor = {"id": "JOB_ONE", "expected_outputs": ["result.txt"]}
        (self.workspace / "result.txt").write_bytes(b"review candidate")
        self.output = {
            "job_id": "JOB_ONE", "status": "ready_for_review",
            "summary": "The model reports success.", "artifacts": ["result.txt"],
            "tests": ["model self-report"], "limitations": [],
        }

    def inspect(self):
        (self.workspace / "MODEL_RESULT.json").write_text(json.dumps(self.output), encoding="utf-8")
        return controller.inspect_result(self.workspace, self.descriptor, self.frozen, 0, {"input_tokens": 9}, "session-one", False)

    def test_model_claim_remains_review_candidate(self):
        result = self.inspect()
        self.assertEqual(result["status"], "READY_FOR_REVIEW")
        self.assertNotIn("last_verified_progress_at", result)
        self.assertEqual(result["artifacts"][0]["sha256"], controller.sha_bytes(b"review candidate"))
        self.assertIn("no installation or physical test", result["scope"])

    def test_changed_input_makes_result_incomplete(self):
        (self.workspace / "inputs" / "source.txt").write_bytes(b"modified")
        result = self.inspect()
        self.assertEqual(result["status"], "INCOMPLETE_NO_REPLAY")
        self.assertFalse(result["inputs_unchanged"])

    def test_frozen_input_alias_is_not_new_artifact(self):
        self.descriptor["expected_outputs"] = []
        self.output["artifacts"] = ["./inputs/source.txt"]
        with self.assertRaises(RuntimeError):
            self.inspect()

    def test_result_path_cannot_escape_workspace(self):
        self.output["artifacts"] = ["../outside.txt"]
        with self.assertRaises(RuntimeError):
            self.inspect()


if __name__ == "__main__":
    unittest.main()


class ProjectModelPolicy(unittest.TestCase):
    def test_central_model_and_effort_override_job(self):
        config = {"codex_executable": "codex", "model": "gpt-6.2-sol", "reasoning_effort": "high"}
        for effort in ("low", "medium", "high", "xhigh"):
            args = controller.command(config, {"reasoning_effort": effort}, Path("workspace"))
            self.assertEqual(args[args.index("--model") + 1], "gpt-6.2-sol")
            self.assertIn('model_reasoning_effort="high"', args)

    def test_noncompliant_profile_rejected(self):
        for model, effort in (("gpt-6.2-astra", "high"), ("gpt-6.2-sol", "medium")):
            with self.assertRaises(Exception):
                controller.command({"codex_executable": "codex", "model": model, "reasoning_effort": effort}, {}, Path("workspace"))


class DispatchContractR37(unittest.TestCase):
    def test_exact_deliverables_are_in_prompt(self):
        names = ["module_r2.py", "test_module_r2.py", "README_R2.md"]
        p = controller.job_prompt({"id": "JOB_R2", "prompt": "Bounded task", "expected_outputs": names})
        self.assertIn(json.dumps(names), p)
        self.assertIn("verify each named deliverable exists", p)

    def test_verified_dependency_required_when_declared(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "queue").mkdir()
            desc = {"id":"NEXT_JOB","kind":"development","offline_only":True,"max_seconds":60,
                    "dependencies":["PRIOR"],"verified_dependencies":["PRIOR"]}
            controller.atomic(root / "queue/1.json", desc)
            conf = {"enabled":True,"max_ai_starts_per_24h":12,"max_job_seconds":120}
            state = {"jobs":{"PRIOR":{"status":"READY_FOR_REVIEW"}},"ai_starts":[],"active_job":None}
            self.assertEqual(controller.select_job(root,conf,state,{})[1],"NO_NEW_WORK")
            state["jobs"]["PRIOR"]["integration_state"]="VERIFIED_OFFLINE_CANDIDATE_ONLY"
            self.assertEqual(controller.select_job(root,conf,state,{})[1],"READY")
