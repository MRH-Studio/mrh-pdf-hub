# Worker capacity and conversion latency

These measurements predate the Atlas cutover. To repeat them, set the dedicated test credential described in [deployment](DEPLOYMENT.md). Atlas round-trip latency and the VPS workload require fresh measurements before using these figures for capacity planning.

The Windows test host reported four logical CPUs and two worker slots. Each synthetic user uploaded a small generated PDF through a separate authenticated API client. The test used in-process HTTP transport, a temporary MongoDB replica set, the real worker and native subprocesses. It downloaded each result and checked the first page's rotation. This workload excludes public network, Tunnel, Redis and VPS storage latency.

| Simultaneous users | Completed | API submission p95 (s) | Batch wall time (s) | Peak worker tree RSS (MB) | Peak job files (MB) | Sampled tree CPU (s) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 2.328 | 6.11 | 148.41 | 0.004 | 4.11 |
| 5 | 5 | 2.234 | 7.44 | 204.19 | 0.014 | 9.11 |
| 10 | 10 | 2.359 | 11.34 | 203.66 | 0.025 | 14.14 |
| 25 | 25 | 2.890 | 29.72 | 204.45 | 0.059 | 26.98 |
| 50 | 50 | 3.265 | 55.50 | 204.58 | 0.114 | 49.14 |

All 91 rotation jobs completed. Disk sampling covers job directories only. CPU samples use cumulative process CPU times and can miss short-lived children. The database, browser, operating system and external scratch space require additional resources. Per-job queue and processing times are in the local report `.private/hardening-capacity.json`.

| Rotation users | p95 queue wait (s) | p95 processing (s) |
| ---: | ---: | ---: |
| 1 | 0.372 | 5.544 |
| 5 | 5.468 | 2.686 |
| 10 | 8.222 | 2.516 |
| 25 | 25.680 | 3.298 |
| 50 | 50.775 | 3.150 |

## Simultaneous Office uploads

A separate one-page DOCX comparison measured 90.14 seconds with a new cold profile, 15.34 seconds to prepare a reusable pristine profile, and 70.48 seconds to convert with a private copy of the prepared profile. Both outputs contained the expected text. Pre-initialization moved some work off the request path. Native startup and conversion still dominated this small input. The comparison ran on the Windows development machine while other non-Office tests were active. It does not isolate CPU, antivirus or filesystem contributions. The local timing record is `.private/final-solo-office.json`.

| Generated input | Queue wait (s) | Processing (s) | Output check |
| --- | ---: | ---: | --- |
| DOCX | 68.936 | 87.198 | PDF with expected text |
| XLSX | 0.333 | 68.319 | PDF with expected text |
| PPTX | 156.468 | 50.788 | PDF with expected text |

Three independent submissions completed in 207.58 seconds with a sampled peak worker tree RSS of 580.08 MB. Earlier simultaneous Windows Word processes exhausted the 180-second deadline. A solitary preview conversion previously took 43.1 seconds. These measurements demonstrate successful queueing and conversion on the tested host. They do not establish lower single-document latency. The initial benchmark also spent 55.11 seconds starting a worker with synchronous profile initialization. The preview worker now initializes its profile in the background so ordinary PDF jobs can proceed during cold start. A subsequent 1- and 5-user run reported its first worker heartbeat after 4.69 seconds.

The worker admits one top-level Office import at a time and sizes its general pool from host and container resources. It stages a pristine LibreOffice profile and each import receives a private copy. A new native process still starts per import. An Office-heavy workload will spend more time waiting than a rotation workload. Nested workflow and batch operations can have different resource use. Preserve the default worker count on the first VPS rehearsal. Measure with representative page counts, fonts and formats before adding workers or raising quotas.

A final rerun exercised the updated graceful worker shutdown. All six rotations and all three simultaneous Office submissions completed, and the worker exited cleanly. The Office batch took 279.23 seconds. Word processed for 88.07 seconds, Excel for 142.98 seconds and PowerPoint for 44.32 seconds. Worker startup took 15.20 seconds on this run. Together the runs show substantial host-load variability. The corresponding per-job measurements are in `.private/final-worker-shutdown.json`.

## Repeat the measurements

Install the native dependencies in [deployment](DEPLOYMENT.md). On an isolated Linux test host run:

```sh
MRH_INTEGRATION=1 MRH_LOAD_LEVELS=1,5,10,25,50 MRH_BENCH_OFFICE=1 \
MRH_BENCH_REPORT=.private/capacity-results.json \
.venv/bin/python -m pytest -q tests/test_capacity.py
```

Select a shorter ordered subset to limit resource use. On Windows set the same variables in PowerShell. Compare admission p95, queue times for each tier, batch completion, memory headroom, failures and sustained queue growth before assigning a VPS capacity target.
