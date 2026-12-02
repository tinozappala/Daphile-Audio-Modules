"""Analyze one saved A07 trace and its manifest, without host acquisition."""

import argparse
from bisect import bisect_right
import hashlib
import json
from pathlib import Path
import re
import sys


SCHEMA = "a07-transition-manifest-r1"
RATES = (44100, 48000, 44100)
NOMINAL_NS = 20_000_000_000
PHASES = ("warmup", "steady_1", "change_1", "steady_2", "change_2", "steady_3")
MARKERS = (
    "WARMUP_BEGIN", "STEADY_1_BEGIN", "CHANGE_1_BEGIN", "STEADY_2_BEGIN",
    "CHANGE_2_BEGIN", "STEADY_3_BEGIN", "STEADY_3_END",
)
EVENTS = ("xrun", "darc_xrun_transition")
LOSS_FIELDS = ("overrun", "commit_overrun", "dropped_events")
# ftrace text grammar and integer conversion follow the supplied engine-idle
# parser. The capture envelope and marker contract are specific to A07.
LINE = re.compile(
    r"^\s*(.*?)-([0-9]+)\s+\[([0-9]+)\]\s+\S+\s+"
    r"([0-9]+)\.([0-9]{1,9}):\s+([a-zA-Z0-9_]+):\s*(.*)$"
)
HEADER = re.compile(
    r"^#\s*entries-in-buffer/entries-written:\s*([0-9]+)/([0-9]+)"
    r"(?:\s+#P:[0-9]+)?\s*$"
)


class AnalysisError(ValueError):
    """The supplied evidence does not meet the offline contract."""


def need(condition, message):
    if not condition:
        raise AnalysisError(message)


def fields(value, label, required=(), optional=()):
    need(type(value) is dict, f"{label}: expected object")
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    need(not missing, f"{label}: missing {', '.join(sorted(missing))}")
    need(not extra, f"{label}: unexpected fields {', '.join(sorted(extra))}")
    return value


def uint(value):
    return type(value) is int and value >= 0


def identifier(value):
    return type(value) is str and bool(value.strip()) and value == value.strip()


def manifest_contract(manifest):
    fields(manifest, "manifest", (
        "schema", "capture_id", "expected_rates_hz", "steady_duration_ns",
        "trace", "steady_identity",
    ), ("alsa_counters",))
    need(manifest["schema"] == SCHEMA, "unsupported manifest schema")
    capture = manifest["capture_id"]
    need(type(capture) is str and re.fullmatch(r"[A-Za-z0-9_.-]+", capture),
         "invalid capture_id")
    rates = manifest["expected_rates_hz"]
    need(type(rates) is list and all(uint(rate) for rate in rates)
         and tuple(rates) == RATES, "expected_rates_hz must be [44100, 48000, 44100]")

    duration = fields(manifest["steady_duration_ns"], "steady_duration_ns",
                      ("nominal", "min", "max"))
    need(all(uint(value) for value in duration.values())
         and duration["nominal"] == NOMINAL_NS
         and 0 < duration["min"] <= NOMINAL_NS <= duration["max"],
         "steady_duration_ns must specify inclusive bounds around nominal 20000000000")

    identities = fields(manifest["steady_identity"], "steady_identity",
                        ("steady_1", "steady_2", "steady_3"))
    endpoint = None
    for index, rate in enumerate(rates, 1):
        phase = f"steady_{index}"
        row = fields(identities[phase], phase + " identity",
                     ("source_id", "rate_hz", "endpoint_id"))
        need(identifier(row["source_id"]) and identifier(row["endpoint_id"]),
             f"{phase}: nonempty source_id and endpoint_id required")
        need(uint(row["rate_hz"]) and row["rate_hz"] == rate,
             f"{phase}: supplied rate_hz does not match expected {rate}")
        if endpoint is None:
            endpoint = row["endpoint_id"]
        need(row["endpoint_id"] == endpoint, f"{phase}: endpoint_id changed")

    trace = fields(manifest["trace"], "trace", (
        "bytes", "sha256", "clock", "continuous", "enabled_events", "cpus", "per_cpu_loss",
    ))
    need(uint(trace["bytes"]) and trace["bytes"] > 0, "trace.bytes must be positive")
    need(type(trace["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", trace["sha256"]),
         "trace.sha256 must be lowercase SHA-256")
    need(identifier(trace["clock"]) and trace["continuous"] is True,
         "trace requires a declared common clock and one continuous capture")
    enabled = trace["enabled_events"]
    need(type(enabled) is list and len(enabled) == 2
         and all(type(event) is str for event in enabled)
         and set(enabled) == {"snd_pcm/" + event for event in EVENTS},
         "trace.enabled_events must declare both snd_pcm event types")
    cpus = trace["cpus"]
    need(type(cpus) is list and cpus and all(uint(cpu) for cpu in cpus)
         and len(cpus) == len(set(cpus)), "trace.cpus must list distinct capture CPUs")
    losses = fields(trace["per_cpu_loss"], "trace.per_cpu_loss",
                    tuple(str(cpu) for cpu in cpus))
    for cpu, row in losses.items():
        fields(row, f"CPU {cpu} loss", LOSS_FIELDS)
        for name, value in row.items():
            need(uint(value) and value == 0, f"CPU {cpu} {name}: loss must be integer zero")
    return endpoint


def alsa_results(manifest, dac_endpoint):
    supplied = fields(manifest.get("alsa_counters", {}), "alsa_counters", optional=PHASES)
    result = {}
    endpoints = {"dac": dac_endpoint}
    for phase in PHASES:
        roles = fields(supplied.get(phase, {}), f"alsa_counters.{phase}",
                       optional=("dac", "loop"))
        result[phase] = {}
        for role in ("dac", "loop"):
            label = f"{phase} ALSA {role}"
            row = roles.get(role)
            if row is None:
                result[phase][role] = {"status": "not_observable", "delta": None}
                continue
            fields(row, label, ("endpoint_id", "begin", "end"))
            endpoint = row["endpoint_id"]
            need(identifier(endpoint), f"{label}: endpoint_id required")
            need(endpoint == endpoints.setdefault(role, endpoint),
                 f"{label}: inconsistent endpoint_id")
            need(role != "loop" or endpoint != dac_endpoint, f"{label}: aliases DAC")
            begin, end = row["begin"], row["end"]
            for sample in (begin, end):
                fields(sample, label + " sample", ("generation", "value"))
                need(identifier(sample["generation"]) and uint(sample["value"]),
                     f"{label}: invalid generation or value")
            need(begin["generation"] == end["generation"] and begin["value"] <= end["value"],
                 f"{label}: samples are not same-generation monotonic counters; use null")
            result[phase][role] = {
                "status": "supplied_same_generation_delta",
                **row, "delta": end["value"] - begin["value"],
            }
    return result


def parse_trace(raw, capture_id, trace):
    need(len(raw) == trace["bytes"] and hashlib.sha256(raw).hexdigest() == trace["sha256"],
         "trace byte length or SHA-256 does not match manifest")
    need(raw.endswith(b"\n"), "trace must terminate with a newline after trailer")
    lines = raw.decode("utf-8").split("\n")
    lines.pop()  # Final newline.
    need(lines.pop().removesuffix("\r") == f"# A07_END {capture_id}",
         "missing, misplaced or mismatched A07_END trailer")
    header = None
    parsed = 0
    last = -1
    precision = set()
    markers = []
    events = []
    cpus = set(trace["cpus"])
    for lineno, line in enumerate(lines, 1):
        line = line.removesuffix("\r")
        if not line.strip():
            continue
        if line.startswith("#"):
            need(not parsed and not line.startswith(("# A07_END", "# A07 ")),
                 f"line {lineno}: unexpected trace comment or envelope record")
            # Only native header comments are ignored. Explicit loss annotations
            # must not disappear as comments, even before the first event.
            need(not re.search(r"\b(?:lost|dropped|overrun)\b", line, re.I),
                 f"line {lineno}: trace loss diagnostic")
            if line.startswith("# entries-in-buffer/entries-written:"):
                match = HEADER.fullmatch(line)
                need(match and header is None, f"line {lineno}: invalid or duplicate entries header")
                header = tuple(map(int, match.groups()))
            continue
        need(header is not None, f"line {lineno}: missing native entries header")
        match = LINE.fullmatch(line)
        need(match is not None, f"line {lineno}: unparsed ftrace record")
        _, _, cpu, seconds, fraction, kind, body = match.groups()
        need(int(cpu) in cpus, f"line {lineno}: CPU outside declared capture scope")
        at = int(seconds) * 1_000_000_000 + int(fraction.ljust(9, "0"))
        need(at >= last, f"line {lineno}: global trace timestamps regressed")
        last = at
        digits = len(fraction)
        precision.add(digits)
        parsed += 1
        if kind == "tracing_mark_write":
            index = len(markers)
            need(index < len(MARKERS) and body == f"A07 {capture_id} {MARKERS[index]}",
                 f"line {lineno}: unexpected, duplicate or out-of-order marker "
                 f"(expected {MARKERS[index] if index < len(MARKERS) else 'none'})")
            need(not markers or at > markers[-1]["at_ns"],
                 f"line {lineno}: coincident marker timestamps or nonpositive phase duration")
            markers.append({"name": MARKERS[index], "at_ns": at, "fractional_digits": digits})
        else:
            need(kind in EVENTS, f"line {lineno}: event outside A07 capture scope: {kind}")
            events.append((at, kind))
    need(header is not None and header[0] == header[1] == parsed,
         "incomplete trace or loss: entries-in-buffer, entries-written and parsed rows must agree")
    need(len(markers) == len(MARKERS),
         f"missing marker {MARKERS[len(markers)] if len(markers) < len(MARKERS) else ''}")
    return markers, events, sorted(precision), parsed


def analyze(raw, manifest):
    """Return a descriptive report only after the offline integrity checks pass."""
    endpoint = manifest_contract(manifest)
    alsa = alsa_results(manifest, endpoint)
    trace = manifest["trace"]
    markers, events, precision, parsed = parse_trace(raw, manifest["capture_id"], trace)
    boundaries = [marker["at_ns"] for marker in markers]
    duration = manifest["steady_duration_ns"]
    counts = [{event: 0 for event in EVENTS} for _ in range(len(PHASES) + 2)]
    for at, kind in events:
        counts[bisect_right(boundaries, at)][kind] += 1
    phases = {}
    for index, phase in enumerate(PHASES):
        begin, end = boundaries[index:index + 2]
        measured = end - begin
        row = {
            "begin_marker": MARKERS[index], "end_marker": MARKERS[index + 1],
            "duration_ns": measured, "trace_events": counts[index + 1],
            "alsa_counters": alsa[phase],
        }
        if phase.startswith("steady_"):
            need(duration["min"] <= measured <= duration["max"],
                 f"{phase}: duration {measured} ns outside [{duration['min']}, {duration['max']}]")
            row["steady_duration_within_bounds"] = True
            row["identity_supplied"] = manifest["steady_identity"][phase]
        elif phase.startswith("change_"):
            source = int(phase[-1]) - 1
            row["expected_from_hz"], row["expected_to_hz"] = RATES[source:source + 2]
        phases[phase] = row
    return {
        "schema": "a07-transition-analysis-r1", "capture_id": manifest["capture_id"],
        "status": "offline_evidence_checks_passed", "physical_qualified": False,
        "physical_identity_verified": False, "boundary_rule": "[begin_ns, end_ns)",
        "expected_rates_hz": manifest["expected_rates_hz"], "steady_duration_ns": duration,
        "trace": {
            "bytes": trace["bytes"], "sha256": trace["sha256"], "parsed_rows": parsed,
            "entries_in_buffer": parsed, "entries_written": parsed,
            "trailer_matched": True, "clock_supplied": trace["clock"],
            "continuous_supplied": trace["continuous"], "cpus_supplied": trace["cpus"],
            "enabled_events_supplied": trace["enabled_events"],
            "per_cpu_loss_supplied": trace["per_cpu_loss"],
            "timestamp_fractional_digits": precision,
        },
        "markers": markers, "phases": phases,
        "outside_phase_trace_events": {"before": counts[0], "at_or_after_end": counts[-1]},
    }


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, f"duplicate JSON key {key}")
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"),
                              object_pairs_hook=unique_object)
        result = analyze(args.trace.read_bytes(), manifest)
    except (OSError, ValueError) as error:
        print(f"A07 analysis rejected: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
