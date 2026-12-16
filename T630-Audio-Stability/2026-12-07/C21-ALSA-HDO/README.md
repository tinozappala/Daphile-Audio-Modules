# .0895 C21 · ALSA userspace and t630 HDO
7 December 2026

**ALSA 1.2.16.1 is a candidate for physical DAC qualification, not an ISO default.** Signed release source verified and built in private staging. It provided the 56 versioned ALSA imports needed by the stock Squeezelite. The paced A0/B/A1 clone run used 1.2.13 / 1.2.16.1 / 1.2.13. Only the writer's library was changed. All three source/accepted/independent-capture PCM windows matched byte for byte over 974,610 frames at 44.1 kHz stereo S32_LE. No audible or latency claim. Receipt SHA-256 `45a3d5da6a6e7c021fa04c23ab89458a20b9581cfdae0f8d5ee376d230c250b7`.

**Onboard analog HDA did not power down.** A 24-second reversible driver unbind removed it from ALSA, but all samples showed PCI D0, runtime active and zero suspended time. Driver and protected device state were restored. Firmware and USB port settings were not changed. The available HP BIOS-attribute provider did not expose System Audio or USB settings. Root-hub descriptors do not advertise power switching. Logical device removal and cutting VBUS or power rails are distinct.

No production ISO changes. Keep the existing T2 profile and validated LMS #1280 candidate delta. Explicitly qualify each other CPU/RT/HDO change on its own before promotion.
