# T630 .0895 · T2 at 44.1 kHz

## Physical diagnostic

With the same native CamillaDSP to USB DAC chain, three contiguous windows on one 44.1 kHz source measured 41, 116 and 44 µs wake-to-run p99. Only the four audio task masks changed. A0 and A1 allowed CPUs 2–3, B allowed CPUs 0–3. There were 7,842 matched samples, no observed XRUN markers and no trace loss. The original task policy and playback state were restored.

The narrower-mask windows had 62.1–64.7% lower p99 than the wide-mask window. This is one descriptive physical crossover on different adjacent source windows, not a sound-quality claim, bit-exact USB audit, or native T02/R22 qualification.

The experimental T2 marker already exists in .0895 and the LMS #1280 candidate. No firmware was rebuilt here. A prospective composite profile is not enabled. Three synthetic C2-only trials did not show a repeatable ≥1% p99 gain relative to both controls. No C2 setting was retained.

## Profile gate

Admit a measured change only when effective treatment differs from baseline, the single factor is verified, and the gain is reproducible and distinct from observer uncertainty and control drift. Native payload, role persistence, and installation remain separate checks.
