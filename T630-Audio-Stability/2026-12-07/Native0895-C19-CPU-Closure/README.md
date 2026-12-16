# Native .0895 · C19 CPU phase decision
7 December 2026

Keep the existing T2 audio profile at 1.2 GHz. The 1.4 GHz variant remains restricted to offline benchmarks and controlled testing. No ISO was rebuilt and no permanent runtime changes were made.

- Camilla File→File with 24 biquads per channel consumed 9.22–12.25% less CPU time at 1.4 GHz, with nine matching outputs over the declared test scope.
- Three physical C18 triads showed 7.55–8.20% lower aggregate CPU time for the four measured audio roles. The p99 latency change did not replicate.
- C19 captured three independent host USB payloads at 44.1 kHz. A0 at 1.2 GHz and B at 1.4 GHz matched byte for byte over the 882,000 evaluation frames and the warm-up and guard. A1 at 1.2 GHz differed from A0 in 49 evaluation frames. No reported USBMON drops. The baseline control failed, so the overall trial is NOT_QUALIFIED for native promotion. This is neither an analog measurement nor an audibility finding.

## Gates that remain open

1. A07 writer provenance and the actual ALSA write/commit path, generation-bound ownership, and exact native recovery.
2. T02 independent native counter semantics, an accepted-frame ledger, reference-only verification and observer overhead across matched A0/B/A1 captures. The 44.1 kHz decision window has 882,000 frames, in addition to the declared warm-up and guard. Test and account for clock, queue, and event-loss boundaries. On T02, unlike C19, only B adds the observer under test.
3. R22 final promotion still requires the A07/T02 end-to-end gates, qualified candidate/rollback, component ABI and build provenance, product tests and operations evidence. The verified historical fixture remains scoped and does not imply a native PASS.

C19 triad receipt SHA-256 `0e403fc8388d3a684c48f21916e674413ac48a7a238f710c0c07850376a29a02`. Raw captures and source audio are not published.
