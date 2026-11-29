# Daphile Next Audio — CamillaDSP 0.4.76
Snapshot 29 November 2026. Project: Tino Zappala, Milano - 2026.

Experimental baseline qualified on HP t630, firmware fw2611280799, kernel 6.12.117-rt23; LMS 9.0.3; CamillaDSP engine 5.0.0-beta.2. **Level A remains open.** This is a source-only archive, not an installer or a new firmware release.

## Contents
- Exact text members of the installed CamillaDSP 0.4.76 candidate archive; the engine executable and guard shared object are intentionally excluded. Retain the original license files and upstream licensing obligations; no claim that third-party components are MIT.
- Exact repaired host broker source, read-only DARC policy evaluator and the policy contract.
- Master Plan A/B/C/D, kernel workstream, aggregated verified qualification evidence, and SHA-256 manifest.
- Original installed archive SHA-256: dc3ee889eda25782b7e9906f281b122971b69ba1436b50cc5f50a055da52029f.

## Verified baseline
The compatibility change suspends only EQ bands at explicitly excluded PCM rates, preserving static gains and the saved preset, and automatically restores the EQ at compatible rates. The physical 176.4 -> 352.8 -> 44.1 kHz test passed. The gain-only candidate passed 118 controller/model/API tests, 9 UI fixtures and 6 exact-engine file tests.
PCM24 at 44.1/48 kHz and DSD64/128/256 via DoP: five RME USB pre-FX captures, 3,980,700 stereo source-reference frames exactly matched, 5,270,100 frames captured, 43 seconds across the capture windows.
Continuous XRUN campaign: 338.989 seconds, 55 selections including 20 pairs 96/48 kHz, all 114 markers, four CPUs, no ordinary or transition XRUN and no reported trace loss.
Policy contract: 31/31 before + 32/32 after process recreation, 8/8 persistence conditions, 14/14 evaluator regression tests. No additional policy writer or daemon.
The source-only snapshot does not constitute a complete rebuild of the upstream engine or guard binary. No analog-output claim, no continuous sample capture across rate transitions, no DSD-native payload claim, and no exhaustive proof of scheduler syscall authority.
Remaining gates: matched three-series A/B/A for the PCM guard, kernel and buffer matrix with stock reference, prolonged stability, and the remaining native DSD and out-of-PCM policy checks. Preserve universal recovery and do not promote T630 Native before the required gates.
