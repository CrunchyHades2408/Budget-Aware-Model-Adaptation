# phase0_feasibility/ (isolated Phase 0 work)

Temporary feasibility experiments approved for Phase 0 (DECISION_LOG A-01). **Not part of the research engine.**
Results here are *pilot measurements* and must not be reported as experimental results.

| Folder | Decision | What | Key outputs |
|---|---|---|---|
| `d01_d03_data/` | D-01, D-02, D-03, D-04 | Network accessibility log; Yahoo Finance probe run in the user's browser (20 candidate stocks + NIFTY 50) | `NETWORK_LOG.md`, `browser_probe.js`, `probe_results.json`, `quality_summary.csv` |
| `d06_fit_time/` | D-06 | Fit times of the 4 proposed model configurations on an 18-feature design matrix, W ∈ {250 … 2,500}, repeated, single thread, on two machines | `pilot_fit_time.py`, `results_cloud_container.json`, `results_laptop_vm.json`, `fit_time_summary.csv`, `fit_time_table.md`, logs |
| `runtime_enforcement/` | D-07 | Persistent spawn-worker deadline/kill probe | `watchdog_probe.py`, `results_cloud_container.json`, `results_laptop_vm.json` |
| `dependency_checks/` | ADR-005 | River 0.27.0 API check; Windows wheel availability for Python 3.11–3.13 | `river_api_check.md`, `windows_wheel_check.md` |

## Environments used

| Name | Hardware | OS | Python / numpy / sklearn |
|---|---|---|---|
| cloud_container | Intel Xeon @ 2.30 GHz, 2 vCPU, 7 GB | Linux 6.18 (glibc 2.39) | 3.13.18 / 2.5.3 / 1.9.1 |
| laptop_vm | AMD Ryzen 5 4600H (4 vCPU visible to the VM), 3 GB | Linux 6.8 (Ubuntu 22.04, glibc 2.35), VM on the user's Windows laptop | 3.10.12 / 2.2.6 / 1.7.2 |
| browser | Claude desktop app built-in browser on the user's laptop network | Windows host | n/a |

## Limitations

* Fit-time pilot uses a **synthetic** design matrix of the real shape (the workspace cannot download market data),
  not real NSE values.
* Neither timing environment is the final project environment (native Windows, Python 3.12).
* The cloud run used the script before the `--windows` option was added (SHA-256 `c575186d…`); the laptop runs used the
  final version (`4ce741c8…`). Measurement code is identical.
* The laptop run was split into four foreground invocations because background processes in that shell are killed
  when a call returns (see `d06_fit_time/log_laptop_vm.txt`).
