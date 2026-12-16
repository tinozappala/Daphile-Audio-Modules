# Native .0895 · C20 stock Squeezelite writer
7 December 2026

The original shipped Squeezelite wrote to the guest ALSA loopback through `snd_pcm_mmap_commit`. There were 2,989 observed commits and 1,056,930 accepted frames in the full ledger. One open epoch and one writer thread cover the 974,610-frame fixture (882,000 evaluation frames plus warm-up and guard). The deterministic source, accepted frames and independent arecord capture matched byte for byte. The host repeated the comparison after VM shutdown with all three raw digests verified.

The virtual PCM was S32_LE stereo at 44.1 kHz, with period 441 and buffer 1,764 frames. Unit tests cover negative and short returns, grants and ring boundaries. No new runtime or ISO changes. This proves an observed ALSA call and its accepted payload in the isolated clone. It does not prove stock build provenance, A07 ownership and exact restore, T02 physical reference or observer overhead, or R22 final release. The diagnostic is not a shipping profile.

R4 receipt SHA-256 `a8fccda9977deb7034c43d2d383518f4f4bc73bdb740541fb3cb27ae96f5c265`.
