# Daphile Next Audio — native migration candidate and A06 evidence

Date: 2026-11-29. Experimental stock-kernel lab candidate only, not a production release.

## Migration correction
On a previously booted stock DATA volume the native bootstrap encountered an existing LMS tree without the native CamillaDSP/RME plugins. A new helper installs only missing factory-approved packages, preserving existing plugin directories and explicit preferences. The bootstrap invokes it before native host initialization. Corrupt archives, indirect paths and invalid preferences fail closed. Existing incomplete/unowned audio-host state is not automatically adopted.

- Final helper SHA-256: b577f238a2467e0359f417cccf3412076af7e4291c0d4c042dfc1d2c5c36f4fd
- Bootstrap SHA-256: b47e10a453639ba10f8e459c101a3ae23cdd0e48efcec59addd84142e503742b
- Final revision regression: 11/11; actual archived stock preference migration: PASS; VM on the actual archived stock DATA: 19/19 checks, normal shutdown, no unrelated plugin-state or extension-setting changes.
- VM firmware fw2611290762; exact stock kernel 6.12.30, exact CamillaDSP 0.4.76 archive and repaired broker. Candidate rootfs SHA-256 a3fc727ec42345bf0c11d954f2b8efe274fbf1d15b0974b2494ad818927eacbe. Not installed on physical hardware. Files are candidate source, not a standalone installer or full firmware.

## A06 controlled laboratory evidence
12 independent KVM boots in three stock1024/RT1024/RT2048/stock1024 sequences with common initramfs and identical ALSA probe. 96/96 PCM probes passed, no integrity errors. Intervals exceeding twice the configured period: stock1024 1851/7200; RT1024 897/3600; RT2048 0/1734. These are ALSA Loopback intervals, not physical DAC XRUNs or CamillaDSP chunks. At 44.1/48 kHz neither 1024 configuration had late intervals. QEMU CPU includes boot and does not establish general RT advantage. The current RT kernel also passed 60/60 concurrent 192 kHz/256-frame synthetic probes across three VM boots, with complete traces and no ordinary or transition XRUN. Historical causal attribution remains unresolved.

Physical stock 0.4.76 audio control was verified on the external USB, with internal SATA disabled and original RT state restored. An initial metric window contained two unrelated running audio endpoints; it is excluded from a matched comparison. Stock ALSA XRUN counters are unavailable, not zero. Level A remains open; no production promotion or claims of a purely kernel-derived sound-quality benefit.

Original release source snapshot remains unchanged. This directory contains the VM-qualified migration delta only.
