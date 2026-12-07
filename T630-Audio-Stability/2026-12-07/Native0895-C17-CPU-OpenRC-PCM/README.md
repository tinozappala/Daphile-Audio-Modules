# T630 Native0895 C17 · CPU policy, OpenRC, PCM

The physical bench held T2 constant at 44.1 kHz. A separate A/B/A trial changed each factor temporarily. All reported policies were restored, and all four trials had zero observed XRUN markers and no trace loss.

| Factor | A0 / B / A1, wake-to-run p99 |
| --- | ---: |
| LMS mask 0–1 | 62 / 54 / 56 µs |
| BusyBox logging mask 0–1 | 50 / 48 / 106 µs |
| FIFO processing 10 to 15 | 98 / 104 / 106 µs |
| Performance governor on policies 2 and 3 | 45 / 46 / 57 µs |

BusyBox logging was lightly loaded. Higher processing priority helped that worker but not the aggregate versus its better control. The performance governor reduced observed CPU ticks but increased measured temperature in this short run. These figures are descriptive, not production qualification.

Two additional independent LMS latency crossovers gave 52 / 104 / 43 µs and 72 / 41 / 104 µs. The effect reversed sign between repeats. The experiment did not qualify the LMS mask as an ISO default.

On the isolated .0895 clone, live LMS and logging daemons received the stored laboratory affinity at OpenRC boot, again after native service restart, and returned to their original affinity after disabling the profile and restarting. Fresh task generations and LMS RPC were verified. No production hook was shipped.

The separate physical playback replay independently captured USB OUT for the LMS factor. A0, B and A1 had zero dropped capture records and the same **882,000 evaluated stereo frames per arm** at 44.1 kHz, plus matching warm-up and guard frames, byte for byte. This is treatment/control digital equivalence for one test item through the active engine, not a bypass comparison or native T02 observer-cost qualification.

The independent window comparator and its regression tests operate on local PCM inputs. This repository does not include captured music, private paths, device identifiers or access parameters.
