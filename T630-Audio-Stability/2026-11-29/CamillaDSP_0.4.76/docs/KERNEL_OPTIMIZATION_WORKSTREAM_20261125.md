# Kernel & Audio Optimization — HP t630
Date: 2026-11-25. Target t630 only; reference 6.12.30-daphile RT.

## Evidence
- STOCK_OPTIMIZATION_SUMMARY_20261125_214059.private.json: 8.005 s uncontrolled observation; 11976 context switches/s, 5689 interrupts/s, xHCI 2130/s, CPU2 xHCI.
- STOCK_THREADS_20261125_214408.private.json: 166 matched threads, three ALSA streams RUNNING at endpoints; IRQ27 FIFO80 CPU2; Squeezelite FIFO45 CPU3; CamillaDSP processing/capture/playback FIFO10 CPU3. ffmpeg, cifsd and softirqs contribute switches. No schedstat data in probe; no continuous XRUN measurement.
- ACTUAL_POLICY_20261125_214504.private.json: processing and AlsaPlayback FIFO with RESET_ON_FORK; FileCapture plain FIFO. Preserve original policy flags during any test.
- CAMILLA_FIFO_ABA_20261125_214449.private.json: preflight rejected policy flag; no changes reached. Corrected execution blocked by client; no candidate measurements or production change.

## Work packages (sequential, separate factors)
K1 Scheduler: attribute switches to threads; controlled idle/playback/load samples, identify periodic polling and unnecessary wakeups. Compare thread-level rates and wake latency.
K2 USB: keep FIFO80 CPU2 initially; identify controller by device path, compare delivery latency and XRUN under load. Do not equate IRQ count with DAC jitter.
K3 Isolation: retain CPU0-1 housekeeping, CPU2 USB, CPU3 audio as reference. Compare service affinity, cpusets, IRQs and boot isolation separately; verify dynamically created threads and recovery.
K4 Locks: diagnostic kernel with lock and scheduler tracing if unavailable on reference. Separate instrumentation overhead from release tests.
K5 AMD: confirm exact CPU topology, cpufreq driver, C-states, frequency and thermal headroom; compare governor only, keep mitigations.
K6 Memory: measure RSS, reclaim, PSI, page faults; no blanket cache dropping or mlockall. MemAvailable ~5.76 million kB in prior snapshot.
K7 Drivers: inventory modules and dependencies; test removal in lab only, preserve required storage, network, USB and audio.
K8 Boot: timestamp kernel/initrd/OpenRC/LMS/ready; separate network/disk wait from kernel work.
K9 I/O: compare existing none scheduler with mq-deadline on relevant physical storage, and read-only NAS workload; avoid modifying music or catalog.
K10 Compiler: controlled GCC/Clang and supported LTO builds with matched source/config; verify modules, boot, audio integrity, size and latency.

## Acceptance
Follow KERNEL_PERFORMANCE_PROTOCOL.md. Compare matched A/B/A with at least 3 runs per condition, identical PCM/DSD workload and buffer settings. Require no observed functional regression, verified recovery and continuous XRUN measurement where available. No claim of sonic improvement from scheduling counters. Candidate must not replace production without qualification.

Next action: fix trial policy check to preserve RESET_ON_FORK and use a permitted execution path; test FIFO10 vs FIFO20 on three audio threads only, restore exact original flags and priorities. If not available, proceed with offline candidate and controlled baseline measurement.
## 2026-11-26 — T630 Native extension approved
K5/K7/K8/K9 feed the new Level C workstream C-TN01..07 defined in MASTER_PLAN_ABCD_20261126.md. Preserve Universal/recovery and RT Lab variants; T630 Native must support Realtek NAS, USB flash/HDD, current and future compatible USB DACs, PCM/native DSD/DoP, CamillaDSP/DARC/LMS/Squeezelite, PEQ, AirPlay Bridge and RAM playback. No pruning, new kernel configuration or physical deployment under C before the preceding gates. Existing A candidate remains unchanged.
