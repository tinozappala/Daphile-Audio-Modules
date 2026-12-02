# Hardware & Driver Optimization ? HDO
Priority: HIGH. Approved scope: HP t630 Native Daphile, integrated with A/B/C/D Master Plan, not a replacement for existing acceptance gates.

## Goal
Improve the actual audio data path (NAS/storage -> RAM -> audio processing -> ALSA/USB DAC) by reducing measured I/O latency, unnecessary wakeups and contention while preserving audio payload, availability, power/thermal safety, and recoverability. No claim of audibility from latency or CPU metrics alone.

## Work packages
| ID | Priority | Scope and first action |
|---|---|---|
| HDO-00 | HIGH | Read-only hardware/driver inventory and mapping of the active audio path; reconcile firmware, kernel, boot and device topology. |
| HDO-01 | HIGH | USB audio snd-usb-audio, xHCI, endpoint/URB lifecycle, IRQ counts and observed discontinuities; identify an evidenced bottleneck before selecting a candidate. |
| HDO-02 | HIGH | PCIe/interrupt delivery, MSI/MSI-X, ASPM/runtime power; compare observed wake/latency behavior. No global toggles or speculative tuning. |
| HDO-03 | HIGH | Ethernet driver actually bound, link and counters, EEE/coalescing/queues when supported; NAS playback with fixed source and network path. |
| HDO-04 | HIGH | Internal SSD/SATA and external USB storage, queue/scheduler/readahead, filesystem read path and direct relevance to C-TN05. No writes to music/NAS. |
| HDO-05 | HIGH | RAM playback, buffering, memory faults, DMA/pressure and unnecessary copying; no disabling integrity or isolation controls. |
| HDO-06 | HIGH | Device runtime PM, energy/temperature and stability; only selective reversible changes with measurable justification. |
| HDO-07 | MEDIUM | Graphics, unused peripherals and driver/daemon activity; only remove genuinely unnecessary activity after dependency and recovery review. |
| HDO-08 | HIGH | Integrated regression, persistence, rollback, cold/warm start and release candidate qualification on t630. |

HDO-00 and the analysis of HDO-01/02 are first priority alongside the existing A07/C-TN05 critical path. HDO-03/04/05/06 follow based on observed bottlenecks. Work in parallel only on independent offline tasks; one physical writer. No extra recurring AI jobs, no automatic repetition.

## Comparative acceptance contract
1. Establish an actual baseline, exact hypothesis, affected driver/device and reversible change; pin sources/configuration, identify the restore procedure and predeclare primary metric, resolution, decision threshold and relevant guard metrics before testing.
2. Use real music with 44.1 kHz priority, separate warmup and 20 s measured windows; use matched track, volume, profile, endpoint, transport, workload and observer configuration. A/B/A where practical, counterbalance/repeat only as needed for a reliable result; include distinct transition checks where relevant, and extend to 48/96/192 kHz and DSD64/128/256 native/DoP as supported and required by the change. Never rerun already qualified work without a specific scope delta.
3. Collect applicable metrics: wakeup-to-run median/p95/p99/max and valid sample counts, audio XRUN and trace loss, USB error/endpoint/transfer evidence when available, CPU time, IRQ rates, I/O latency/throughput and network errors, RAM/page faults, temperature and power when measured. Record observer overhead and distinguish unavailable data from zero.
4. Require no relevant new XRUN, payload corruption, trace loss, transport regressions or unreconciled user-state changes. For bypass/integrity tests require the applicable exact PCM/DSD oracle; for DSP preserve the defined processed-output oracle. Do not equate packet counts with bit-exactness.
5. Keep a candidate only if its preregistered improvement exceeds measurement uncertainty and is reproducible with no unacceptable guard regression; otherwise restore baseline and record FAIL or INCONCLUSIVE. A fixture, static audit or VM is not a physical PASS. No blanket disabling of power management, IOMMU/security protections, USB controllers or driver offloads; no firmware/BIOS/GRUB changes by this workstream without separate qualified path and explicit scope.
6. Apply existing project locks, identity/boot/owner checks, exact restore and durable receipts; do not replay uncertain mutations. Respect B12/B14 exclusions, no /proc/PID/exe, no SSH/account/hostkey/firewall changes, no t620/ZAP_PC, no E:/music/NAS writes. Keep current P0 and RME version unless new qualification explicitly supports a change.
7. Deterministic reads/tests/analysis locally whenever sufficient; GPT-6.2 Sol high only for necessary bounded Codex work, shared existing AI budget. Use existing 5/10/15/30/60 minute workflows and approved publication selection; never publish private hardware identity, raw logs or configuration.

First deliverable: HDO-00 inventory receipt; use it to pick a single justified HDO-01/02 candidate, qualify the observer/restore before any comparative physical mutation. Existing A07 transition reconciliation and C-TN05 VM resource gate remain open.
