"""A virtual-time fixture and offline tests. No host adapter is loaded."""

from dataclasses import replace
import json
import unittest

import a07_transition_acquisition_contract_r1 as acq
from inputs import a07_transition_trace_analyzer_r1 as analyzer


NS = 1_000_000_000
TENTH = NS // 10
PLAN = acq.Plan("fixture-r1", ("fixture-44a", "fixture-48", "fixture-44b"), "fixture-dac")
ENV = acq.Environment("boot-fixture", "firmware-fixture", "kernel-fixture", "worker-fixture",
                      "0.4.86", "P0", "protected-fixture")
USER = acq.UserState(("user-a", "user-b", "user-a"), 2, "stop", 0,
                     30, 2, 0, "peq-fixture", "rme-fixture")
LABELS = ("WARMUP_BEGIN", "STEADY_1_BEGIN", "CHANGE_1_BEGIN", "STEADY_2_BEGIN",
          "CHANGE_2_BEGIN", "STEADY_3_BEGIN", "STEADY_3_END")


class Fixture:
    def __init__(self, fault=None):
        self.fault, self.t = fault, 0
        self.prior_trace = "prior-trace-fixture"
        self.transport, self.active, self.position = "stop", None, 0
        self.audio_revision = 0
        self.ring, self.trace_revision = None, 20
        self.mutations, self.pending, self.rows = [], [], []
        self.source_settled, self.clock_markers = [], []
        self.user = USER
        self.foreign = acq.Trace("foreign", "foreign-gen", "running", 0, "global",
                                 (0,), (0,), (), True, (1024,), 0, ())
        if fault == "preexisting":
            self.ring = "foreign"

    def now_ns(self):
        return self.t

    def wait_until(self, deadline):
        assert deadline > self.t
        if self.transport == "play":
            self.position += deadline - self.t
        self.t = deadline
        while self.pending and self.pending[0][0] <= self.t:
            at, effect = self.pending.pop(0)
            assert at == self.t
            effect()

    def schedule(self, effect):
        self.pending.append((self.t + 2 * TENTH, effect))

    def checkpoint(self, deadline):
        assert self.t <= deadline
        quiescent = not self.pending and not (self.fault == "pending-restore" and
                                               "restore_user" in dict(self.mutations))
        return acq.Checkpoint(ENV, self.user, self.prior_trace, (0, 3), quiescent)

    def playback(self, deadline):
        assert self.t <= deadline
        identity = self.active
        if self.fault == "steady-mismatch" and identity and self.position >= 5 * NS:
            identity = replace(identity, endpoint_id="other-dac")
        return acq.Playback(self.t, ENV, self.transport, identity, self.audio_revision,
                            self.position, True)

    def trace(self, deadline):
        assert self.t <= deadline
        if self.ring is None:
            return None
        if self.ring == "foreign":
            return self.foreign
        loss = (acq.CpuLoss(0, 0, 0, 0), acq.CpuLoss(3, 0, 0, 0))
        if self.ring == "frozen":
            if self.fault == "loss":
                loss = loss[:1] + (acq.CpuLoss(3, 0, 0, 1),)
            if self.fault == "missing-counter":
                loss = loss[:1]
        cpus = (0,) if self.fault == "incomplete-cpus" else (0, 3)
        revision = self.trace_revision
        if self.fault == "trace-discontinuous" and self.t > 5 * NS and self.ring == "running":
            revision += 2
        return acq.Trace(PLAN.capture_id, "instance-fixture", self.ring, revision,
                         "global", cpus, (0, 3),
                         ("snd_pcm/xrun", "snd_pcm/darc_xrun_transition"), True,
                         (4096, 4096), len(self.rows), loss)

    def apply(self, intent, deadline):
        assert self.t <= deadline and intent.capture_id == PLAN.capture_id
        action = intent.action
        assert action not in [value for value, _ in self.mutations]
        self.mutations.append((action, self.t))
        if action in ("play", "change_1", "change_2"):
            assert self.ring == "running"
            assert self.playback(deadline) == intent.expected_playback
            if action != "play":
                assert self.transport == "play"
                assert self.clock_markers[-1][0] == ("CHANGE_1_BEGIN" if action == "change_1"
                                                      else "CHANGE_2_BEGIN")
            if action == "change_1" and self.fault == "timeout":
                raise acq.UncertainAck("not settled")

            def switch():
                self.audio_revision += 1
                if action == "change_1" and self.fault == "transient-stop":
                    self.audio_revision += 2  # PLAY->STOP and STOP->PLAY cannot disappear.
                self.transport = "play"
                self.active = intent.target
                if action == "change_1" and self.fault == "wrong-rate":
                    self.active = replace(self.active, rate_hz=96000)
                self.position = 0
                self.source_settled.append((action, self.t))
                self.user = replace(USER, queue=USER.queue + (intent.target.source_id,),
                                    index=len(USER.queue), transport="play", rme="owned-muted")
            self.schedule(switch)
            if action == "change_2" and self.fault == "uncertain-success":
                raise acq.UncertainAck("lost acknowledgement")
            return

        def set_trace(state):
            self.ring = state
            self.trace_revision += 1

        if action == "prepare_trace":
            self.schedule(lambda: set_trace("ready"))
        elif action == "start_trace":
            assert self.ring == "ready"
            self.schedule(lambda: set_trace("running"))
        elif action == "freeze_trace":
            assert self.ring == "running"
            if self.fault == "freeze-uncertain":
                raise acq.UncertainAck("unresolved freeze")
            self.schedule(lambda: set_trace("frozen"))
        elif action == "remove_trace":
            assert self.ring in ("ready", "frozen")
            if self.fault == "prior-trace-changed":
                self.prior_trace = "different-global-settings"
            self.schedule(lambda: set_trace(None))
        elif action == "restore_user":
            def restore():
                self.user = USER if self.fault != "failed-restore" else replace(USER, queue=USER.queue[:2],
                                                                                index=0)
                self.transport, self.active, self.position = "stop", None, 0
            self.schedule(restore)
        else:
            raise AssertionError(action)

    def mark(self, capture, name, deadline):
        assert self.t <= deadline and self.ring == "running" and self.transport == "play"
        assert capture == PLAN.capture_id
        self.clock_markers.append((name, self.t))
        # A distinct but rate-compatible clock origin; events still use native order.
        at = 100_000 * NS + self.t
        if name == "CHANGE_1_BEGIN":
            # At the boundary, XRUN belongs to change_1 even before the marker row.
            if self.fault == "bad-duration":
                at -= TENTH
            self.rows.append((at, 0, "xrun", "fixture-xrun"))
        self.rows.append((at, 0, "tracing_mark_write", f"A07 {capture} {name}"))
        if name == "STEADY_2_BEGIN":
            self.rows.append((at, 0, "darc_xrun_transition", "fixture-transition"))
        return self.t

    def export(self, max_bytes, deadline):
        assert self.ring == "frozen"
        header = f"# tracer: nop\n# entries-in-buffer/entries-written: {len(self.rows)}/{len(self.rows)} #P:2\n"
        lines = []
        for at, cpu, event, body in self.rows:
            seconds, fraction = divmod(at, NS)
            lines.append(f"fixture-9 [{cpu:03d}] .... {seconds}.{fraction:09d}: {event}: {body}\n")
        raw = (header + "".join(lines)).encode("ascii")
        if self.fault == "truncated":
            raw = raw[:raw.rfind(b"\n", 0, -1) + 1]
        assert len(raw) < max_bytes
        return acq.Export(raw, self.trace(deadline), self.fault != "no-eof")


class AcquisitionTest(unittest.TestCase):
    def capture(self, fault=None):
        fixture = Fixture(fault)
        return fixture, acq.run(fixture, PLAN)

    def assert_failed(self, result, code, restored=True):
        self.assertEqual(result.receipt["status"], "failed_no_replay")
        self.assertEqual(result.receipt["restore_verified"], restored)
        self.assertIsNone(result.raw)
        self.assertIsNone(result.manifest)
        self.assertIsNone(result.analysis)
        if code:
            self.assertEqual(result.receipt["primary_failure"]["code"], code)

    def test_complete_native_fixture_against_reviewed_analyzer(self):
        fake, result = self.capture()
        self.assertEqual(result.receipt["status"], "offline_capture_complete")
        # Consume final serialization with the unmodified analyzer.
        report = analyzer.analyze(result.raw, json.loads(json.dumps(result.manifest)))
        self.assertEqual(report, result.analysis)
        self.assertEqual(report["status"], "offline_evidence_checks_passed")
        self.assertIs(report["physical_qualified"], False)
        self.assertIs(report["physical_identity_verified"], False)
        self.assertEqual(report["trace"]["parsed_rows"], 9)
        self.assertEqual(report["trace"]["cpus_supplied"], [0, 3])  # CPU 3 has no retained rows.
        self.assertEqual(report["trace"]["per_cpu_loss_supplied"]["3"],
                         {"overrun": 0, "commit_overrun": 0, "dropped_events": 0})
        self.assertEqual(report["steady_duration_ns"], {"nominal": 20 * NS,
                         "min": 19_990_000_000, "max": 20_050_000_000})
        self.assertEqual([m["name"] for m in report["markers"]], list(LABELS))
        rows = report["phases"]
        phases = ("warmup", "steady_1", "change_1", "steady_2", "change_2", "steady_3")
        self.assertEqual([rows[p]["duration_ns"] for p in phases],
                         [2 * NS, 20 * NS, 2 * TENTH, 20 * NS, 2 * TENTH, 20 * NS])
        self.assertEqual([rows[p]["identity_supplied"]["rate_hz"] for p in phases[1::2]],
                         [44100, 48000, 44100])
        self.assertEqual(rows["steady_1"]["trace_events"]["xrun"], 0)
        self.assertEqual(rows["change_1"]["trace_events"]["xrun"], 1)
        self.assertEqual(rows["steady_2"]["trace_events"]["darc_xrun_transition"], 1)
        self.assertEqual(rows["steady_3"]["alsa_counters"]["dac"]["status"], "not_observable")
        self.assertEqual([action for action, _ in fake.mutations],
                         ["prepare_trace", "start_trace", "play", "change_1", "change_2",
                          "freeze_trace", "remove_trace", "restore_user"])
        marks, actions, observed = map(dict, (fake.clock_markers, fake.mutations, fake.source_settled))
        self.assertLess(actions["start_trace"], marks["WARMUP_BEGIN"])
        for n in (1, 2):
            label = f"change_{n}"
            self.assertLessEqual(marks[f"CHANGE_{n}_BEGIN"], actions[label])
            self.assertLess(actions[label], observed[label])
            self.assertLessEqual(observed[label], marks[f"STEADY_{n+1}_BEGIN"])
        self.assertLessEqual(marks["STEADY_3_END"], actions["freeze_trace"])
        self.assertEqual(len(result.receipt["samples"]), 62)
        self.assertTrue(result.receipt["restore_verified"])
        self.assertEqual(fake.user, USER)

    def test_mismatch_and_hidden_stop_fail_before_next_phase(self):
        for fault, code in (("steady-mismatch", "steady_identity_or_progress_changed"),
                            ("wrong-rate", "not_a_direct_owned_playback_edge"),
                            ("transient-stop", "not_a_direct_owned_playback_edge")):
            with self.subTest(fault=fault):
                fake, result = self.capture(fault)
                self.assert_failed(result, code)
                self.assertNotIn("change_2", dict(fake.mutations))
                self.assertNotIn("STEADY_2_BEGIN", dict(fake.clock_markers))

    def test_pending_change_timeout_no_replay(self):
        fake, result = self.capture("timeout")
        self.assert_failed(result, "postcondition_timeout")
        self.assertEqual(result.receipt["primary_failure"]["phase"], "change_1")
        self.assertEqual([name for name, _ in fake.mutations].count("change_1"), 1)
        self.assertIn(("change_1", "ack_uncertain_no_replay"), result.receipt["actions"])
        self.assertEqual(fake.t - dict(fake.mutations)["change_1"], 5 * NS + 6 * TENTH)

    def test_uncertain_ack_reconciled_without_reissuing(self):
        fake, result = self.capture("uncertain-success")
        self.assertEqual(result.receipt["status"], "offline_capture_complete")
        self.assertIn(("change_2", "ack_uncertain_no_replay"), result.receipt["actions"])
        self.assertEqual([name for name, _ in fake.mutations].count("change_2"), 1)

    def test_missing_and_nonzero_loss_or_incomplete_coverage_fail(self):
        for fault, code in (("loss", "trace_loss"),
                            ("missing-counter", "trace_missing_or_invalid_counter"),
                            ("incomplete-cpus", "trace_configuration_or_cpu_coverage"),
                            ("trace-discontinuous", "trace_discontinuity")):
            with self.subTest(fault=fault):
                fake, result = self.capture(fault)
                self.assert_failed(result, code)
                self.assertIsNone(fake.ring)
                if fault == "loss":
                    self.assertEqual(result.receipt["observed_loss"][1]["dropped_events"], 1)

    def test_native_export_must_be_complete_and_timed(self):
        for fault, code in (("truncated", "r1_rejected_export"),
                            ("no-eof", "export_incomplete_or_unbounded"),
                            ("bad-duration", "r1_rejected_export")):
            with self.subTest(fault=fault):
                _, result = self.capture(fault)
                self.assert_failed(result, code)

    def test_failed_exact_restore_withholds_pair(self):
        fake, result = self.capture("failed-restore")
        self.assert_failed(result, None, restored=False)
        self.assertIsNone(result.receipt["primary_failure"])
        self.assertEqual(result.receipt["cleanup_failures"],
                         [{"phase": "restore_readback", "code": "postcondition_timeout"}])
        self.assertTrue(result.receipt["owned_trace_absent"])
        self.assertFalse(result.receipt["original_user_verified"])
        self.assertNotEqual(fake.user, USER)

    def test_uncertain_freeze_never_replayed_and_user_still_restored(self):
        fake, result = self.capture("freeze-uncertain")
        self.assert_failed(result, "postcondition_timeout", restored=False)
        self.assertEqual(fake.ring, "running")
        self.assertEqual(fake.user, USER)
        self.assertNotIn("remove_trace", dict(fake.mutations))
        self.assertEqual([name for name, _ in fake.mutations].count("freeze_trace"), 1)
        self.assertFalse(result.receipt["owned_trace_absent"])

    def test_equal_snapshots_do_not_cover_pending_restore_effects(self):
        _, result = self.capture("pending-restore")
        self.assert_failed(result, None, restored=False)
        self.assertTrue(result.receipt["original_user_verified"])
        self.assertFalse(result.receipt["quiescence_verified"])

    def test_prior_trace_drift_fails_and_is_not_overwritten(self):
        fake, result = self.capture("prior-trace-changed")
        self.assert_failed(result, None, restored=False)
        self.assertEqual(fake.prior_trace, "different-global-settings")
        self.assertFalse(result.receipt["prior_trace_verified"])

    def test_foreign_instance_refused_without_mutation(self):
        fake, result = self.capture("preexisting")
        self.assert_failed(result, "trace_scope_already_exists", restored=False)
        self.assertFalse(fake.mutations)
        self.assertEqual(fake.ring, "foreign")


if __name__ == "__main__":
    unittest.main()
