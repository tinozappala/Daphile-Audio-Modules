# R6c-LAB physical qualification checkpoint

**Decision: NO-GO for promotion.** The image remains a lab candidate.

- The R6c lab image booted from removable media with the installed SSD unmounted. CamillaDSP 0.4.98, native rate-default resolution and the new C33 pins were present. C33 started automatically and its USB IRQ affinity was effective on the configured core.
- The player volume configuration contained neither rate override. The native defaults were `RESAMPLE=exception` and `RATELIMIT=0`. The initial synthetic 44.1 kHz PCM run through Camilla and the transition to STOP with PCM closed completed without inserting explicit overrides.
- The subsequent STOP-to-PLAY edge test did not complete. The controller reported `fault-paused` and required recovery in the isolated lab session. The synthetic queue and its preferences were restored. USB head/tail integrity, play-phase XRUNs and p99 latency were not qualified.
- Reproduce the failed reopen with event timestamps at the native player, route controller and ALSA worker. Collect the first failure before cleanup. Repeat STOP-to-PLAY, head/tail USB integrity and timed traces on a single build before promoting.
