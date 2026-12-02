"""Hand-checkable offline fixtures for the transition receipt."""

import contextlib
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from a07_transition_trace_analyzer_r1 import AnalysisError, analyze, main


# The 10-billion-second origin would hide nanosecond differences in a float.
# Offsets at the seven markers: 0, 2 s, 22 s, 22 s + 3 ns,
# 42 s + 3 ns, 43 s + 3 ns, 63 s + 3 ns.
MARKER_ROWS = """+capture-11 [000] .... 10000000000.000000: tracing_mark_write: A07 trial-a WARMUP_BEGIN
capture-11 [000] .... 10000000002.000000: tracing_mark_write: A07 trial-a STEADY_1_BEGIN
capture-11 [000] .... 10000000022.000000: tracing_mark_write: A07 trial-a CHANGE_1_BEGIN
capture-11 [000] .... 10000000022.000000003: tracing_mark_write: A07 trial-a STEADY_2_BEGIN
capture-11 [000] .... 10000000042.000000003: tracing_mark_write: A07 trial-a CHANGE_2_BEGIN
capture-11 [000] .... 10000000043.000000003: tracing_mark_write: A07 trial-a STEADY_3_BEGIN
capture-11 [000] .... 10000000063.000000003: tracing_mark_write: A07 trial-a STEADY_3_END
""".splitlines()


def event(ts, name):
    return f"pcm-worker-7 [001] .... {ts}: {name}: card=7 device=2"


def evidence(rows=MARKER_ROWS, written=None):
    n = len(rows)
    if written is None:
        written = n
    raw = ("# tracer: nop\n#\n"
           f"# entries-in-buffer/entries-written: {n}/{written}   #P:2\n"
           + "\n".join(rows) + "\n# A07_END trial-a\n").encode()
    manifest = {
        "schema": "a07-transition-manifest-r1",
        "capture_id": "trial-a",
        "expected_rates_hz": [44100, 48000, 44100],
        "steady_duration_ns": {"nominal": 20000000000, "min": 20000000000,
                               "max": 20000000000},
        "steady_identity": {
            "steady_1": {"source_id": "item-a", "rate_hz": 44100, "endpoint_id": "dac-a"},
            "steady_2": {"source_id": "item-b", "rate_hz": 48000, "endpoint_id": "dac-a"},
            "steady_3": {"source_id": "item-c", "rate_hz": 44100, "endpoint_id": "dac-a"},
        },
        "trace": {
            "clock": "global", "continuous": True, "cpus": [0, 1],
            "enabled_events": ["snd_pcm/xrun", "snd_pcm/darc_xrun_transition"],
            "per_cpu_loss": {
                "0": {"overrun": 0, "commit_overrun": 0, "dropped_events": 0},
                "1": {"overrun": 0, "commit_overrun": 0, "dropped_events": 0},
            },
        },
    }
    return bind(raw, manifest)


def bind(raw, manifest):
    manifest["trace"].update(bytes=len(raw), sha256=sha256(raw).hexdigest())
    return raw, manifest


class TransitionAnalyzerTests(unittest.TestCase):
    def test_exact_durations_and_half_open_counts(self):
        a, b, c, d, e, f, g = MARKER_ROWS
        rows = [
            event("9999999999.999999", "xrun"),
            event("10000000000.000000", "xrun"), a,
            event("10000000001.9", "darc_xrun_transition"),
            b, event("10000000002.000000", "darc_xrun_transition"),
            event("10000000022.000000", "xrun"), c,
            event("10000000022.000000001", "xrun"),
            event("10000000022.000000002", "darc_xrun_transition"),
            event("10000000022.000000003", "xrun"), d,
            e, event("10000000042.000000003", "darc_xrun_transition"),
            event("10000000042.999999999", "xrun"),
            f, event("10000000043.000000003", "xrun"),
            event("10000000062.999999999", "darc_xrun_transition"),
            event("10000000063.000000003", "darc_xrun_transition"), g,
        ]
        result = analyze(*evidence(rows))
        observed = {
            name: (row["duration_ns"], row["trace_events"]["xrun"],
                   row["trace_events"]["darc_xrun_transition"])
            for name, row in result["phases"].items()
        }
        self.assertEqual(observed, {
            "warmup": (2_000_000_000, 1, 1),
            "steady_1": (20_000_000_000, 0, 1),
            "change_1": (3, 2, 1),
            "steady_2": (20_000_000_000, 1, 0),
            "change_2": (1_000_000_000, 1, 1),
            "steady_3": (20_000_000_000, 1, 1),
        })
        self.assertEqual(result["outside_phase_trace_events"], {
            "before": {"xrun": 1, "darc_xrun_transition": 0},
            "at_or_after_end": {"xrun": 0, "darc_xrun_transition": 1},
        })
        self.assertEqual(result["trace"]["parsed_rows"], 20)
        self.assertEqual(result["trace"]["timestamp_fractional_digits"], [1, 6, 9])
        self.assertEqual(result["markers"][2]["fractional_digits"], 6)
        self.assertEqual(result["markers"][3]["at_ns"], 10_000_000_022_000_000_003)
        self.assertEqual(result["phases"]["change_2"]["expected_to_hz"], 44100)

    def test_zero_trace_events_is_not_physical_qualification_or_alsa_zero(self):
        raw, manifest = evidence()
        manifest["alsa_counters"] = {
            "steady_1": {
                "dac": {"endpoint_id": "dac-a",
                        "begin": {"generation": "d0", "value": 9007199254740993},
                        "end": {"generation": "d0", "value": 9007199254740993}},
                "loop": {"endpoint_id": "loop-a",
                         "begin": {"generation": "l0", "value": 41},
                         "end": {"generation": "l0", "value": 43}},
            },
            "change_1": {"dac": None},
        }
        result = analyze(raw, manifest)
        self.assertIs(result["physical_qualified"], False)
        self.assertIs(result["physical_identity_verified"], False)
        self.assertEqual(result["phases"]["steady_2"]["identity_supplied"]["rate_hz"], 48000)
        for row in result["phases"].values():
            self.assertEqual(row["trace_events"], {"xrun": 0, "darc_xrun_transition": 0})
        roles = result["phases"]["steady_1"]["alsa_counters"]
        self.assertEqual((roles["dac"]["delta"], roles["loop"]["delta"]), (0, 2))
        self.assertEqual(result["phases"]["change_1"]["alsa_counters"],
                         {role: {"status": "not_observable", "delta": None}
                          for role in ("dac", "loop")})

    def test_missing_duplicate_reordered_and_foreign_markers(self):
        a, b, c, d, e, f, g = MARKER_ROWS
        cases = [
            ([a, b, c, d, e, f], "missing marker STEADY_3_END"),
            ([a, b, b, c, d, e, f, g], "duplicate"),
            ([a, b, c.replace("CHANGE_1_BEGIN", "STEADY_2_BEGIN"),
              d.replace("STEADY_2_BEGIN", "CHANGE_1_BEGIN"), e, f, g], "out-of-order"),
            ([a.replace("trial-a", "other"), b, c, d, e, f, g], "unexpected"),
        ]
        for rows, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(AnalysisError, reason):
                analyze(*evidence(rows))

    def test_coincident_or_overlapping_boundaries(self):
        for at, reason in [("10000000022.000000", "nonpositive"),
                           ("10000000021.999999999", "regressed")]:
            rows = MARKER_ROWS.copy()
            rows[3] = rows[3].replace("10000000022.000000003", at)
            with self.subTest(at=at), self.assertRaisesRegex(AnalysisError, reason):
                analyze(*evidence(rows))

    def test_duration_bounds_are_explicit_and_inclusive(self):
        rows = MARKER_ROWS.copy()
        rows[-1] = rows[-1].replace("10000000063.000000003", "10000000063.000000004")
        raw, manifest = evidence(rows)
        with self.assertRaisesRegex(AnalysisError, "steady_3: duration 20000000001 ns"):
            analyze(raw, manifest)
        manifest["steady_duration_ns"]["max"] += 1
        result = analyze(raw, manifest)
        self.assertEqual(result["phases"]["steady_3"]["duration_ns"], 20000000001)
        del manifest["steady_duration_ns"]["nominal"]
        with self.assertRaisesRegex(AnalysisError, "missing nominal"):
            analyze(raw, manifest)

    def test_trailer_byte_binding_and_entry_reconciliation(self):
        raw, manifest = evidence()
        with self.assertRaisesRegex(AnalysisError, "SHA-256"):
            analyze(raw.replace(b"tracer: nop", b"tracer: NOP"), manifest)
        cases = [
            (raw[:-1], "newline"),
            (raw.replace(b"# A07_END trial-a\n", b""), "trailer"),
            (raw.replace(b"# A07_END trial-a", b"# A07_END trial-b"), "trailer"),
            (raw + b"# extra\n", "trailer"),
            (raw.replace(b"7/7", b"8/8"), "parsed rows"),
            (raw.replace(b"7/7", b"7/8"), "parsed rows"),
            (raw.replace(b"# entries-in-buffer/entries-written: 7/7   #P:2\n", b""),
             "missing native entries header"),
            (raw.replace(b"# A07_END", b"CPU:1 [LOST 1 EVENTS]\n# A07_END"), "unparsed"),
        ]
        for changed, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(AnalysisError, reason):
                analyze(*bind(changed, deepcopy(manifest)))

    def test_each_loss_counter_required_and_zero_even_for_marker_only_trace(self):
        raw, manifest = evidence()
        for counter in ("overrun", "commit_overrun", "dropped_events"):
            for mode in ("missing", "nonzero", "bool"):
                current = deepcopy(manifest)
                # CPU 1 has no rows in this trace, but still requires loss evidence.
                loss = current["trace"]["per_cpu_loss"]["1"]
                if mode == "missing":
                    del loss[counter]
                else:
                    loss[counter] = 1 if mode == "nonzero" else False
                with self.subTest(counter=counter, mode=mode):
                    with self.assertRaisesRegex(AnalysisError, counter):
                        analyze(raw, current)
        del manifest["trace"]["per_cpu_loss"]["1"]
        with self.assertRaisesRegex(AnalysisError, "missing 1"):
            analyze(raw, manifest)

    def test_missing_capture_and_identity_evidence(self):
        raw, manifest = evidence()
        cases = [
            (("trace", "per_cpu_loss"), None, "missing per_cpu_loss"),
            (("trace", "continuous"), False, "continuous capture"),
            (("trace", "clock"), "", "common clock"),
            (("trace", "enabled_events"), ["snd_pcm/xrun"], "both snd_pcm"),
            (("trace", "cpus"), [1], "unexpected fields 0"),
            (("steady_identity", "steady_2", "source_id"), None, "missing source_id"),
            (("steady_identity", "steady_2", "rate_hz"), 44100, "does not match"),
            (("steady_identity", "steady_2", "endpoint_id"), "another", "endpoint_id changed"),
            (("expected_rates_hz",), None, "missing expected_rates_hz"),
            (("expected_rates_hz",), [44100, 44100, 48000], "expected_rates_hz must"),
        ]
        for path, replacement, reason in cases:
            current = deepcopy(manifest)
            node = current
            for key in path[:-1]:
                node = node[key]
            if replacement is None:
                del node[path[-1]]
            else:
                node[path[-1]] = replacement
            with self.subTest(path=path, replacement=replacement):
                with self.assertRaisesRegex(AnalysisError, reason):
                    analyze(raw, current)

    def test_out_of_scope_cpu_and_event(self):
        raw, manifest = evidence()
        for changed, reason in [
            (raw.replace(b"[000]", b"[099]", 1), "CPU outside"),
            (raw.replace(b"tracing_mark_write", b"unrelated", 1), "outside A07 capture"),
            (raw.replace(b"10000000000.000000", b"10000000000.0000000000"),
             "unparsed ftrace"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(AnalysisError, reason):
                analyze(*bind(changed, deepcopy(manifest)))

    def test_invalid_alsa_pairs_are_not_interpreted_as_zero(self):
        raw, manifest = evidence()
        counter = {"endpoint_id": "dac-a", "begin": {"generation": "g1", "value": 5},
                   "end": {"generation": "g2", "value": 5}}
        manifest["alsa_counters"] = {"change_1": {"dac": counter}}
        with self.assertRaisesRegex(AnalysisError, "same-generation"):
            analyze(raw, manifest)
        counter["end"] = {"generation": "g1", "value": 4}
        with self.assertRaisesRegex(AnalysisError, "monotonic"):
            analyze(raw, manifest)
        counter["end"]["value"] = 5
        manifest["alsa_counters"]["change_1"]["loop"] = counter
        with self.assertRaisesRegex(AnalysisError, "aliases DAC"):
            analyze(raw, manifest)

    def test_file_cli_success_and_error_without_partial_json(self):
        # Keep test inputs inside the worker workspace.
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            trace = Path(directory) / "trace.txt"
            manifest_path = Path(directory) / "manifest.json"
            raw, manifest = evidence()
            trace.write_bytes(raw)
            valid_json = json.dumps(manifest)
            args = ["--trace", str(trace), "--manifest", str(manifest_path)]
            manifest_path.write_text(valid_json, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args), 0)
            self.assertIs(json.loads(output.getvalue())["physical_qualified"], False)
            manifest_path.write_text('{"capture_id":"duplicate",' + valid_json[1:],
                                     encoding="utf-8")
            with (contextlib.redirect_stdout(io.StringIO()) as output,
                  contextlib.redirect_stderr(io.StringIO()) as errors):
                self.assertEqual(main(args), 2)
            self.assertEqual(output.getvalue(), "")
            self.assertIn("duplicate JSON key capture_id", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
