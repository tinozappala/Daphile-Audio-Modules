A07 Transition Acquisition Contract R1
======================================

Offline candidate. Call run(adapter, Plan(capture_id, sources, endpoint_id))
with a new adapter scope and opaque aliases. There is no executable operator,
transport, device access, file output, new dependency or background worker.
The checked-in test supplies the only adapter implementation. The contract
imports the supplied, unmodified R1 analyzer under inputs/ and returns its
analysis along with the exact native trace plus trailer and the R1 manifest
only after acquisition AND exact cleanup pass. All results, including the
fixture analyzer report, have physical_qualified=false. A07 stays open.

Predeclared acquisition and acceptance
--------------------------------------

Capture one private instance continuously. Prepare an initially empty,
zero-loss ring, start once, and confirm the trace postcondition before any
playback. Confirm actual PCM playback at 44100 on the first source, then place
WARMUP_BEGIN. Warmup is a separate nominal 2 s hold, not measured steady time.

  Native marker       Gate / next operation
  WARMUP_BEGIN        First source/rate/endpoint confirmed, trace already live
  STEADY_1_BEGIN      Warmup elapsed and the same playback still verified
  CHANGE_1_BEGIN      20 s steady at 44100 ended; only then request 48000
  STEADY_2_BEGIN      Direct live change observed on second source at 48000
  CHANGE_2_BEGIN      20 s steady at 48000 ended; only then request 44100
  STEADY_3_BEGIN      Direct live change observed on third source at 44100
  STEADY_3_END        20 s steady at 44100 ended; only then freeze trace

The adapter schedules with a monotonic control clock. Sleep targets are fixed
offsets from each committed begin marker, not 20 s from a later observation.
Control-clock closing markers are due from 20.000 to 20.050 s after opening.
All three native marker-to-marker durations must fall in the inclusive
[19.990, 20.050] s R1 interval. The 50 ms upper allowance is a proposed cap
for observation, scheduling and marker-write lateness, not extra planned
measurement. The 10 ms lower allowance covers disagreement between the
control-clock marker witness and the native timestamp interval. For every
adjacent marker pair the two elapsed intervals must agree within 10 ms,
irrespective of clock origin. Each native marker must display at least six
fractional digits. Display precision is not proof of timer resolution, and
neither tolerance was calibrated on hardware. R1 counts in half-open
intervals with timestamp ties at boundaries assigned to the next phase.

Poll postconditions every 100 ms while still pending, within phase deadlines.
Record coherent actual identity/position samples every second during warmup
and each steady. Require forward position progress at each scheduled sample
and recheck identity, generation and position around each marker. At a direct
change the old live tuple may remain pending. Only the exact new live tuple
with one relevant state edge completes the transition. A stop, pause,
unexpected source/endpoint/rate, health drop, ambiguous history or extra edge
fails, including one hidden between polling samples. No deliberate stop,
restore, source reset or fresh play between the two changes. A stream may
reconfigure internally only if the adapter can still prove one direct
effective change without a transport stop or unidentified/foreign interval.

Whole capture has 105 s of control-clock budget. Admission, each trace
operation group, initial play readiness, and each change have separately
bounded 5 s deadlines, including settling and trace-marker work where
applicable. There is a separate 15 s cleanup reserve with trace teardown
budgeted first, independent user restore next and final readback within the
reserve. A read or wait outside its allowed interval is rejected. Python cannot preempt a
nonreturning injected call. A real adapter must enforce I/O deadlines and
prevent delayed writes from escaping their admitted scope.

Trace, export and evidence
--------------------------

* Leave prior tracing untouched. Exclusively own a fresh generation in a
  private trace instance. Never adopt a preexisting instance by name. Read
  back a common, cross-CPU sortable global clock, exact full online-CPU mask
  and per-CPU inventory, a verified positive usable ring size per CPU (64 MiB
  total maximum), and only snd_pcm/xrun and snd_pcm/darc_xrun_transition
  enabled, both unfiltered. Record only those events and A07 markers in the
  native stream. The inventory includes CPUs with no retained event. A
  marker's CPU or the optional native header #P is not a coverage proof.
* Trace.revision represents *all* lifecycle, configuration, CPU coverage,
  buffer generation/reset and destructive reader edges, not a counter
  incremented by the caller when it sends a command. Between the ready and
  frozen readbacks, the only allowed edges are start and freeze. Do not
  clear/reset the buffers or counters mid-session, read a draining pipe,
  change filters or clock, hotplug CPUs, rotate segments or consume a
  competing reader. Validate full inventory and the three genuine nonnegative
  integer overrun, commit_overrun and dropped_events counters at the
  readbacks, all zero from ready through frozen/export. Missing counters or
  ambiguous kernel semantics are errors, never default zeros.
* A marker witness is the control-clock instant of a confirmed completed
  marker insertion into the owned live generation, not a client ACK or a
  timestamp from request submission. Validate the bulk native stream against
  those witnesses after freeze. No resend of a marker on uncertain delivery.
* Only after confirming freeze, obtain an exact bounded binary read to
  verified EOF (16 MiB native maximum), none of it destructively, coupled to
  that same frozen readback. Verify state, entries and counters before,
  during and after export. Preserve the native UTF-8 bytes and ordering,
  including the header and native line endings. No trimming, sorting,
  filtering, concatenating or substituting a header, row or counter. R1
  requires the native entries-in-buffer and entries-written figures to equal
  parsed event rows, and the orchestrator reconciles this count to the frozen
  readback. Report loss as failure, not as XRUN totals. Only append
  "# A07_END <capture_id>" with newline after complete export and loss checks.
  Bind the exact resulting bytes (including trailer) with length and SHA-256.
  This hashes the trace, not any live executable, and proves no provenance.
* Optional ALSA DAC and loop counters are omitted in this contract. The
  analyzer reports them as not_observable. Never invent zero, combine roles
  or equate either trace event count to a unique DAC or loop fault.

Identity, isolation, restoration and receipts
---------------------------------------------

The supplied .86 host/guest/playback sources were read as references only.
Their relevant semantics are a fresh matching boot and running worker
generation with readiness and same native target, P0 and protected state
continuity, observed playback rather than a successful RPC, private trace
instance ownership, durable no-replay intent, preserve the original ordered
queue including duplicates and remove only owned changes, and independent
final verification of original app and shared trace state. Their one-window
observer and stop/select playback workflow are not operators for this job.

Checkpoints (under the same scope) contain the exact ordered queue, index,
transport, integer bookmark, volume/repeat/shuffle, PEQ, complete functional
RME state, native environment/protected state, prior instrumentation identity
and the full online topology. This candidate admits .86 P0 and an original
STOP bookmark below 100 ms, and requires restoring that exact position,
not any other value inside the admission range. Capture starts only on a
quiescent checkpoint with a vacant private slot. Changing profiles, services,
affinity, user preferences or unrelated instrumentation is outside scope.
Opaque aliases must preserve equality over full privately observed state,
not be constant labels. Keep any raw private details out of publishable
sources and public receipts.

Playback observations must bind selected media to actual advancing active
playback, verified effective PCM rate and physical DAC/stream binding plus
healthy processing on the admitted boot, worker birth and readiness
generation. The adapter must supply a coherent, fresh observation and a
continuous revision history of effective source/rate/endpoint, transport,
readiness/health and generation edges. Query snapshots alone cannot rule
out a stop and restart in a polling gap. Use native event/readback evidence,
including history completeness, or reject admission. Compare the prior
expected playback state/revision and owned scope atomically with the effects
of each play/change intent. For playing state, time may advance but the
identity/revision and ownership must not change.

Each logical mutator is issued once. An uncertain reply allows read-only
reconciliation to an exact observable postcondition, never blind retry or a
dependent action before verification. A matching snapshot does not suffice
if an earlier effect can still arrive. The adapter must hold the exclusive
coordination scope across capture and final readback, fence late effects, and
use a durable per-capture intent/ownership journal (before any effect, also
for individual queue, transport and mute operations hidden inside a logical
intent). Reject reused capture IDs across process restarts. Real recovery
must use the journal and fresh readbacks, not replay this function. The
offline Result receipt is in memory only, and the fake uses an in-memory
operation log. No persistence or crash recovery is claimed here.

On failure, freeze at most once if an owned running trace is observed. Remove
only our verified inactive instance, after safely draining/fencing our
pending operations, and never write shared trace settings to mask drift.
Attempt safe user reconciliation even when trace teardown fails. In user
restore, compare latest actual state against the original and the known
owned journal, refuse ambiguous/external changes, stop only owned playback,
remove only exact owned queue edits, restore the original selection/bookmark,
then restore only owned mute changes after confirming health. Nothing may
silently overwrite foreign work or force unmute. Independently re-read
owned-instance absence, exact original user and environmental state and
unchanged prior trace/topology, then require no unfenced pending effect.
Report primary and cleanup failures separately with no replay. Do not return
an analyzer-ready pair when any check fails, including incomplete cleanup.
The receipt reports admitted trace readbacks, actual sampled progress,
marker witnesses, observed nonzero loss when structurally complete, attempted
operations and what final readback could or could not verify.

Remaining real integration and verification
-------------------------------------------

This contract intentionally leaves the real adapter absent. Integration must
provide authorized single-owner admission and crash-safe journaling/fencing,
bind native identities and read-only admitted source selection, implement and
prove truly direct switching and complete asynchronous state-history evidence,
qualify real trace isolation, clock/witness alignment, CPU inventory, buffer
capacity and kernel counter/entry/export semantics, and verify exact restore
and foreign-state preservation under timeout, disconnect or failure. Also
needed are secure handling of private receipts and representative validation
of adapter deadlines, capture overhead and the nominated timing bounds. An
adapter that can only poll or cannot prove any prerequisite must refuse this
contract. No physical dispatch, execution of reference operators, physical
measurement, qualification, build, install or observer affinity was done.

Bounded verification
--------------------

  python -B -m unittest -v test_a07_transition_acquisition_contract_r1
  python -B -c "from pathlib import Path; files=('a07_transition_acquisition_contract_r1.py','test_a07_transition_acquisition_contract_r1.py'); [compile(Path(p).read_bytes(), p, 'exec') for p in files]; import a07_transition_acquisition_contract_r1, test_a07_transition_acquisition_contract_r1"

The test embeds the synthetic native trace generator so no fourth fixture
file is needed. It crosses the full state machine using delayed readbacks,
then submits the complete successful trace and serialized manifest to the
unmodified analyzer. Fault cases include identity drift, hidden stop, missing
or nonzero loss, incomplete CPU coverage, trace interruption, invalid
duration, incomplete export, unresolved effects and unverified restoration.
