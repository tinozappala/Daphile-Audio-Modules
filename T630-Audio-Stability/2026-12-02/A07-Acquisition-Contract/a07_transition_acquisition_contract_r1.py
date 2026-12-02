"""Bounded A07 orchestration against an injected adapter. No host operations."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import re
from typing import Protocol

from inputs import a07_transition_trace_analyzer_r1 as r1


MS = 1_000_000
SECOND = 1000 * MS
NOMINAL = r1.NOMINAL_NS
MIN_STEADY, MAX_STEADY = NOMINAL - 10 * MS, NOMINAL + 50 * MS
WARMUP = 2 * SECOND
POLL, SAMPLE, EDGE = 100 * MS, SECOND, 50 * MS
PHASE_BUDGET = 5 * SECOND
CAPTURE_BUDGET, CLEANUP_BUDGET = 105 * SECOND, 15 * SECOND
MAX_EXPORT, MAX_RING = 16 * 1024**2, 64 * 1024**2
EVENTS = tuple("snd_pcm/" + name for name in r1.EVENTS)


@dataclass(frozen=True)
class Identity:
    source_id: str
    rate_hz: int
    endpoint_id: str


@dataclass(frozen=True)
class Plan:
    capture_id: str
    sources: tuple[str, str, str]
    endpoint_id: str


@dataclass(frozen=True)
class Environment:
    boot: str
    firmware: str
    kernel: str
    worker_generation: str
    version: str
    profile: str
    protected_state: str


@dataclass(frozen=True)
class UserState:
    queue: tuple[str, ...]
    index: int
    transport: str
    position_ns: int
    volume: int
    repeat: int
    shuffle: int
    peq: str
    rme: str


@dataclass(frozen=True)
class Checkpoint:
    environment: Environment
    user: UserState
    prior_trace: str
    online_cpus: tuple[int, ...]
    quiescent: bool  # All our pending effects resolved or fenced, not merely absent now.


@dataclass(frozen=True)
class Playback:
    at_ns: int  # Control monotonic time of the coherent observation.
    environment: Environment
    transport: str
    identity: Identity | None
    revision: int  # Complete non-resetting history of relevant state edges.
    position_ns: int
    healthy: bool


@dataclass(frozen=True)
class CpuLoss:
    cpu: int
    overrun: int
    commit_overrun: int
    dropped_events: int


@dataclass(frozen=True)
class Trace:
    owner: str
    generation: str
    state: str  # ready, running, frozen
    revision: int  # Changes on configuration/lifecycle/coverage/reset/reader edges.
    clock: str
    cpus: tuple[int, ...]
    online_cpus: tuple[int, ...]
    events: tuple[str, ...]
    unfiltered: bool
    ring_bytes: tuple[int, ...]  # Verified usable bytes aligned to cpus.
    entries: int
    loss: tuple[CpuLoss, ...]


@dataclass(frozen=True)
class Export:
    raw: bytes  # Exact native bytes, without the A07 trailer.
    frozen: Trace  # Actual frozen readback coupled to this export.
    eof: bool


@dataclass(frozen=True)
class Intent:
    action: str
    capture_id: str
    target: Identity | None = None
    expected_playback: Playback | None = None


class UncertainAck(Exception):
    """The operation may have applied. Read back once/poll, never resend."""


class Adapter(Protocol):
    """Every call is foreground and obeys its absolute control-clock deadline."""

    def now_ns(self) -> int: ...
    def wait_until(self, at_ns: int) -> None: ...
    def checkpoint(self, deadline_ns: int) -> Checkpoint: ...
    def playback(self, deadline_ns: int) -> Playback: ...
    def trace(self, deadline_ns: int) -> Trace | None: ...
    def apply(self, intent: Intent, deadline_ns: int) -> None: ...
    def mark(self, capture_id: str, marker: str, deadline_ns: int) -> int: ...
    def export(self, max_bytes: int, deadline_ns: int) -> Export: ...


@dataclass(frozen=True)
class Result:
    receipt: dict
    raw: bytes | None = None
    manifest: dict | None = None
    analysis: dict | None = None


class ContractError(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise ContractError(code)


def token(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", value) is not None


def uint(value):
    return type(value) is int and value >= 0


def cpu_set(value):
    return (type(value) is tuple and bool(value) and all(uint(cpu) for cpu in value)
            and tuple(sorted(set(value))) == value)


class _Run:
    def __init__(self, adapter, plan):
        self.a, self.plan = adapter, plan
        self.last = -1
        self.phase = "admission"
        self.initial = self.ready = None
        self.actions = set()
        self.markers = []
        self.samples = []
        self.frozen = None
        self.last_entries = 0
        self.loss_evidence = None
        self.verified_quiescent = False
        self.verified_trace = self.verified_user = self.verified_prior_trace = False
        self.log = []

    def now(self):
        at = self.a.now_ns()
        require(uint(at) and at >= self.last, "control_clock_invalid")
        self.last = at
        return at

    def budget(self, length=PHASE_BUDGET):
        return min(self.limit, self.now() + length)

    def call(self, deadline, fn, *args):
        require(self.now() <= deadline, "deadline")
        result = fn(*args, deadline)
        require(self.now() <= deadline, "deadline")
        return result

    def sleep(self, at, deadline):
        require(at <= deadline, "deadline")
        if self.now() < at:
            self.a.wait_until(at)
        require(at <= self.now() <= deadline, "wait_outside_budget")

    def poll(self, deadline, read):
        while True:
            result = read(deadline)
            if result is not None:
                return result
            now = self.now()
            require(now < deadline, "postcondition_timeout")
            self.sleep(min(now + POLL, deadline), deadline)

    def act(self, action, deadline, target=None, expected_playback=None):
        require(action not in self.actions, "mutator_replay")
        require(self.now() <= deadline, "deadline")
        self.actions.add(action)
        self.log.append((action, "intent"))
        try:
            self.call(deadline, self.a.apply,
                      Intent(action, self.plan.capture_id, target, expected_playback))
        except UncertainAck:
            self.log.append((action, "ack_uncertain_no_replay"))

    def owned(self, row):
        require(type(row) is Trace and row.owner == self.plan.capture_id
                and token(row.generation) and row.state in ("ready", "running", "frozen")
                and (self.ready is None or row.generation == self.ready.generation),
                "trace_scope_or_generation")

    def trace_read(self, deadline):
        row = self.call(deadline, self.a.trace)
        if row is not None:
            self.owned(row)
        return row

    def trace_check(self, row, state):
        require(type(row) is Trace and row.state == state and uint(row.revision)
                and row.clock == "global" and row.online_cpus == row.cpus == self.initial.online_cpus
                and cpu_set(row.cpus) and cpu_set(row.online_cpus)
                and type(row.events) is tuple and tuple(sorted(row.events)) == tuple(sorted(EVENTS))
                and row.unfiltered is True and uint(row.entries)
                and type(row.ring_bytes) is tuple and len(row.ring_bytes) == len(row.cpus)
                and all(uint(size) and size > 0 for size in row.ring_bytes)
                and sum(row.ring_bytes) <= MAX_RING, "trace_configuration_or_cpu_coverage")
        if self.ready is not None:
            require(row.revision == self.ready.revision + ("ready", "running", "frozen").index(state)
                    and row.ring_bytes == self.ready.ring_bytes, "trace_discontinuity")
        require(type(row.loss) is tuple and len(row.loss) == len(row.cpus)
                and all(type(item) is CpuLoss and uint(item.cpu) and item.cpu == cpu
                        and all(uint(value) for value in
                                (item.overrun, item.commit_overrun, item.dropped_events))
                        for item, cpu in zip(row.loss, row.cpus)), "trace_missing_or_invalid_counter")
        for item in row.loss:
            if item.overrun or item.commit_overrun or item.dropped_events:
                self.loss_evidence = tuple(asdict(item) for item in row.loss)
                raise ContractError("trace_loss")
        require(row.entries >= self.last_entries, "trace_entries_regressed")
        self.last_entries = row.entries
        return row

    def trace_wait(self, state, pending, deadline):
        def read(d):
            row = self.trace_read(d)
            observed = row.state if row else None
            if observed == state:
                return self.trace_check(row, state)
            require(observed == pending, "unexpected_trace_state")
            if row is not None:
                self.trace_check(row, pending)
            return None
        return self.poll(deadline, read)

    def audio(self, deadline):
        before = self.now()
        row = self.call(deadline, self.a.playback)
        require(type(row) is Playback and uint(row.at_ns) and before <= row.at_ns <= self.now()
                and row.environment == self.initial.environment and row.healthy is True
                and uint(row.position_ns) and uint(row.revision), "missing_or_unhealthy_playback")
        return row

    @staticmethod
    def matches(row, target):
        return (row.transport == "play" and type(row.identity) is Identity
                and type(row.identity.rate_hz) is int and row.identity == target)

    def await_target(self, old, target, deadline):
        def read(d):
            row = self.audio(d)
            if self.matches(row, target) and row.revision == old.revision + 1:
                return row
            require(row.transport == old.transport and row.identity == old.identity
                    and row.revision == old.revision and row.position_ns >= old.position_ns,
                    "not_a_direct_owned_playback_edge")
            return None
        return self.poll(deadline, read)

    def stable(self, prior, target, deadline, advancing=False):
        row = self.audio(deadline)
        require(self.matches(row, target) and row.revision == prior.revision
                and row.position_ns >= prior.position_ns
                and (not advancing or row.position_ns > prior.position_ns),
                "steady_identity_or_progress_changed")
        return row

    def marker(self, name, prior, target, deadline):
        self.trace_check(self.trace_read(deadline), "running")
        before = self.stable(prior, target, deadline)
        self.log.append((name, "marker_intent"))
        # A marker needs a confirmed committed write, not merely an RPC acknowledgment.
        at = self.call(deadline, self.a.mark, self.plan.capture_id, name)
        require(uint(at) and before.at_ns <= at <= self.now()
                and at - before.at_ns <= EDGE
                and (not self.markers or at > self.markers[-1][1]), "marker_witness_invalid")
        snapshot = self.stable(before, target, min(deadline, at + EDGE))
        self.markers.append((name, at, snapshot.revision))
        return at, snapshot

    def hold(self, anchor, duration, sample, target):
        for offset in range(SAMPLE, duration + 1, SAMPLE):
            tick = anchor + offset
            self.sleep(tick, min(self.limit, tick + EDGE))
            sample = self.stable(sample, target, min(self.limit, tick + EDGE), advancing=True)
            self.trace_check(self.trace_read(min(self.limit, tick + EDGE)), "running")
            self.samples.append((self.phase, sample.at_ns, sample.revision, sample.position_ns))
        return sample

    @staticmethod
    def snapshot_valid(baseline):
        require(type(baseline) is Checkpoint and type(baseline.environment) is Environment
                and type(baseline.user) is UserState and type(baseline.quiescent) is bool
                and cpu_set(baseline.online_cpus) and token(baseline.prior_trace), "invalid_checkpoint")
        u = baseline.user
        require(all(token(value) for value in asdict(baseline.environment).values())
                and type(u.queue) is tuple and u.queue and all(token(x) for x in u.queue)
                and uint(u.index) and u.index < len(u.queue)
                and token(u.transport) and uint(u.position_ns)
                and all(uint(x) for x in (u.volume, u.repeat, u.shuffle))
                and token(u.peq) and token(u.rme), "invalid_user_or_environment")

    def admit(self):
        plan = self.plan
        require(type(plan) is Plan and token(plan.capture_id) and token(plan.endpoint_id)
                and type(plan.sources) is tuple and len(plan.sources) == 3
                and all(token(s) for s in plan.sources), "invalid_plan")
        deadline = self.budget()
        baseline = self.call(deadline, self.a.checkpoint)
        self.snapshot_valid(baseline)
        env, u = baseline.environment, baseline.user
        require(baseline.quiescent and env.version == "0.4.86" and env.profile == "P0"
                and u.transport == "stop" and u.position_ns < POLL, "unsupported_original_state")
        require(self.call(deadline, self.a.trace) is None, "trace_scope_already_exists")
        self.initial = baseline

    def acquire(self):
        self.admit()
        targets = tuple(Identity(s, hz, self.plan.endpoint_id)
                        for s, hz in zip(self.plan.sources, r1.RATES))
        self.phase = "prepare_trace"
        deadline = self.budget()
        self.act("prepare_trace", deadline)
        self.ready = self.trace_wait("ready", None, deadline)
        require(self.ready.entries == 0, "trace_not_empty_at_baseline")
        self.phase = "start_trace"
        deadline = self.budget()
        self.act("start_trace", deadline)
        self.trace_wait("running", "ready", deadline)
        self.phase = "warmup"
        deadline = self.budget()
        stopped = self.audio(deadline)
        require(stopped.transport == "stop" and stopped.identity is None
                and stopped.position_ns == self.initial.user.position_ns, "original_playback_changed")
        self.act("play", deadline, targets[0], stopped)
        sample = self.await_target(stopped, targets[0], deadline)
        anchor, sample = self.marker(r1.MARKERS[0], sample, targets[0], deadline)
        sample = self.hold(anchor, WARMUP, sample, targets[0])
        opening_deadline = min(self.limit, anchor + WARMUP + EDGE)
        identities = {}
        for index, target in enumerate(targets):
            self.phase = f"steady_{index + 1}"
            begin, sample = self.marker(r1.MARKERS[2 * index + 1], sample, target, opening_deadline)
            identities[self.phase] = asdict(sample.identity)
            sample = self.hold(begin, NOMINAL, sample, target)
            end, sample = self.marker(r1.MARKERS[2 * index + 2], sample, target,
                                      min(self.limit, begin + NOMINAL + EDGE))
            require(NOMINAL <= end - begin <= NOMINAL + EDGE, "control_steady_duration")
            if index < 2:
                self.phase = f"change_{index + 1}"
                opening_deadline = min(self.limit, end + PHASE_BUDGET)
                self.act(self.phase, opening_deadline, targets[index + 1], sample)
                sample = self.await_target(sample, targets[index + 1], opening_deadline)
        self.phase = "freeze_export"
        deadline = self.budget()
        self.act("freeze_trace", deadline)
        frozen = self.frozen = self.trace_wait("frozen", "running", deadline)
        packet = self.call(deadline, self.a.export, MAX_EXPORT)
        require(type(packet) is Export and packet.eof is True and type(packet.raw) is bytes
                and 0 < len(packet.raw) <= MAX_EXPORT and packet.raw.endswith(b"\n"),
                "export_incomplete_or_unbounded")
        require(self.trace_check(packet.frozen, "frozen") == frozen
                and self.trace_check(self.trace_read(deadline), "frozen") == frozen,
                "export_frozen_state_changed")
        self.phase = "r1_validation"
        raw = packet.raw + f"# A07_END {self.plan.capture_id}\n".encode("ascii")
        manifest = {
            "schema": r1.SCHEMA, "capture_id": self.plan.capture_id,
            "expected_rates_hz": list(r1.RATES),
            "steady_duration_ns": {"nominal": NOMINAL, "min": MIN_STEADY, "max": MAX_STEADY},
            "steady_identity": identities,
            "trace": {"bytes": len(raw), "sha256": sha256(raw).hexdigest(), "clock": frozen.clock,
                      "continuous": True, "enabled_events": list(frozen.events),
                      "cpus": list(frozen.cpus),
                      "per_cpu_loss": {str(row.cpu): {key: getattr(row, key) for key in r1.LOSS_FIELDS}
                                       for row in frozen.loss}},
        }
        try:
            analysis = r1.analyze(raw, manifest)
        except ValueError as error:
            raise ContractError("r1_rejected_export") from error
        require(analysis["trace"]["parsed_rows"] == frozen.entries, "export_entry_readback_mismatch")
        # Compare relative intervals, not origins. A sortable trace clock need not
        # have the epoch of the control monotonic clock.
        markers = analysis["markers"]
        require(all(row["fractional_digits"] >= 6 for row in markers), "marker_resolution_too_coarse")
        for i in range(1, len(markers)):
            traced = markers[i]["at_ns"] - markers[i - 1]["at_ns"]
            control = self.markers[i][1] - self.markers[i - 1][1]
            require(abs(traced - control) <= 10 * MS, "trace_control_interval_disagreement")
        require(self.now() <= self.limit, "deadline")
        return raw, manifest, analysis

    def cleanup_trace(self, deadline):
        if "prepare_trace" not in self.actions:
            return
        trace = self.trace_read(deadline)
        if trace is not None and trace.state == "running":
            if "freeze_trace" not in self.actions:
                self.act("freeze_trace", deadline)

            def inactive(d):
                row = self.trace_read(d)
                require(row is not None, "owned_trace_vanished")
                return row if row.state == "frozen" else None
            trace = self.poll(deadline, inactive)
        if trace is not None:
            require(trace.state in ("ready", "frozen"), "trace_not_safe_to_remove")
            self.act("remove_trace", deadline)
            self.poll(deadline, lambda d: True if self.trace_read(d) is None else None)
        # Final independent readback is still required, including fencing any late create.

    def cleanup(self):
        if self.initial is None:
            return []
        self.phase = "trace_cleanup"
        start = self.now()
        self.limit = start + CLEANUP_BUDGET
        failures = []
        try:
            self.cleanup_trace(start + PHASE_BUDGET)
        except Exception as error:
            failures.append(self.failure(error))
        self.phase = "user_restore"
        try:
            if "play" in self.actions:
                self.act("restore_user", start + 2 * PHASE_BUDGET)
        except Exception as error:
            failures.append(self.failure(error))
        self.phase = "restore_readback"
        try:
            def restored(d):
                self.verified_trace = self.verified_user = self.verified_prior_trace = False
                self.verified_quiescent = False
                final = self.call(d, self.a.checkpoint)
                self.snapshot_valid(final)
                self.verified_trace = self.call(d, self.a.trace) is None
                self.verified_user = (final.user == self.initial.user
                                      and final.environment == self.initial.environment)
                self.verified_prior_trace = (final.prior_trace == self.initial.prior_trace
                                             and final.online_cpus == self.initial.online_cpus)
                self.verified_quiescent = final.quiescent
                return True if (self.verified_trace and self.verified_user
                                and self.verified_prior_trace and self.verified_quiescent) else None
            self.poll(self.limit, restored)
        except Exception as error:
            failures.append(self.failure(error))
        return failures

    def failure(self, error):
        # Do not propagate adapter exception text (may contain private identifiers).
        return {"phase": self.phase, "code": str(error) if type(error) is ContractError
                else type(error).__name__}


def run(adapter: Adapter, plan: Plan) -> Result:
    """Run a single capture attempt. Failed attempts never return a valid R1 pair."""
    worker = _Run(adapter, plan)
    primary = None
    packet = ()
    try:
        worker.limit = worker.now() + CAPTURE_BUDGET
        packet = worker.acquire()
    except Exception as error:
        primary = worker.failure(error)
    try:
        cleanup = worker.cleanup()
    except Exception as error:
        cleanup = [worker.failure(error)]
    ok = primary is None and not cleanup
    trace_evidence = {}
    for label, row in (("ready", worker.ready), ("frozen", worker.frozen)):
        if row is not None:
            trace_evidence[label] = {key: value for key, value in asdict(row).items()
                                     if key not in ("owner", "generation")}
    receipt = {"status": "offline_capture_complete" if ok else "failed_no_replay",
               "capture_id": plan.capture_id if type(plan) is Plan and token(plan.capture_id) else None,
               "physical_qualified": False, "primary_failure": primary, "cleanup_failures": cleanup,
               "restore_verified": worker.initial is not None and not cleanup,
               "owned_trace_absent": worker.verified_trace, "original_user_verified": worker.verified_user,
               "prior_trace_verified": worker.verified_prior_trace,
               "quiescence_verified": worker.verified_quiescent,
               "actions": tuple(worker.log), "marker_witnesses": tuple(worker.markers),
               "steady_duration_ns": {"nominal": NOMINAL, "min": MIN_STEADY, "max": MAX_STEADY},
               "trace_readbacks": trace_evidence, "observed_loss": worker.loss_evidence,
               "samples": tuple(worker.samples)}
    return Result(receipt, *packet) if ok else Result(receipt)
