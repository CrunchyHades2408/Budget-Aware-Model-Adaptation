# Testing Strategy

**Status:** Phase 1: 83 tests (unit, integration, leakage) for the data layer. On 2026-12-19, 81 passed and 2 live-network
tests were skipped by design (`docs/TEST_CASES_PHASE1.md`; output in `docs/test_outputs/`). Phase 0 feasibility
scripts are not unit-tested library code.

## 1. Commands (from Phase 1)

```bash
python -m pytest                       # all tests
python -m pytest tests/leakage -q      # leakage suite (mandatory before any phase sign-off)
python -m pytest -m "not slow"         # fast suite
```

## 2. Required categories (spec §12.1) → phase and concrete tests

| Category | Phase | Concrete tests (examples) |
|---|---|---|
| Return calculations | P1 | hand-computed log returns; NaN across a missing session; no return across holidays; adjusted vs unadjusted split-day test |
| Feature windows | P1 | each feature equals a reference implementation; NaN when any window input is missing; scale-invariance (multiplying all prices before date d by k leaves features after d unchanged) |
| Chronological splits / date alignment | P1 | partitions disjoint and ordered; NIFTY aligned by session; special sessions excluded |
| Delayed-feedback arrival | P2 | label for origin t released exactly at t+1+D; D = 0 and D > 0 |
| Labels unavailable before reveal | P2 | no API path returns unreleased labels (property-based test over random D and origins) |
| Drift generator change points and seeds | P2 | same seed → identical bytes; change points match config; regime-specific invariants (SYNTHETIC_DRIFT_DESIGN §7) |
| Decisions and reason codes | P3/P4 | one test per reason code in ADAPTATION_POLICY_DESIGN §4; baselines' trigger rules |
| Budget manager: count and runtime | P4 (interface P3) | N never exceeds K; blocked requests logged; C ≤ B + ε; deployment refused after exhaustion |
| Failed/rejected fits charged | P4 | injected failing estimator and rejected candidate both increase C |
| Hard stop | P4 | over-long fit is killed near the deadline; charged = T_rem; worker restarts; Windows run required |
| End-to-end synthetic integration | P3/P4 | short stream through every policy; outputs validate against the schema |
| Experiment-schema regression | P3 | saved run directory matches `SCHEMA_VERSION` fixtures |
| Engine independent of dashboard | P6 | engine CLI and full test suite pass in a clean environment **without Streamlit installed**; an import-graph test asserts that no module under `src/` imports `streamlit` or `dashboard` |
| Output contract (spec §10.4) | P3/P5/P6 | every dashboard-facing file exists with its schema for a sample experiment; `results/index.csv` is consistent with the run directories |
| Dashboard consistency | P7 | values displayed by each dashboard view equal the engine files they come from (metrics, decision counts, budget totals); real-data drift events are labelled `detected` |
| Point-in-time adjustment (D-04) | P1 | features computed with only prices and corporate actions known up to s equal the features from the fully adjusted history |
| NSE validation tool | P0 (done, synthetic) | `python tools/nse_validation/nse_validate.py selftest`: 9 checks passed on 2026-12-18 (synthetic files only) |
| Leakage (target/feature timestamps) | P1–P4 | every training row satisfies t+1+D ≤ s; feature-hash comparison for perturbed future data (changing data after s must not change any feature or decision at s) |

## 3. Phase 0 verification performed (not unit tests)

| Check | Result | Evidence |
|---|---|---|
| Same pilot measurement code on both machines | Cloud run used `pilot_fit_time.py` SHA-256 `c575186d…`; laptop runs used `4ce741c8…`. The only difference is the added `--windows` CLI option (same patch applied on both copies; checksums matched after patching) | d06_fit_time logs |
| Laptop results transfer integrity | SHA-256 `a3166388…` identical on device and workspace | d06_fit_time |
| River API smoke test | ADWIN and PH alarms after a synthetic mean shift | dependency_checks/river_api_check.md |
| Hard-stop probe | 3/3 deadlines enforced on both Linux environments | runtime_enforcement/results_*.json |

## 4. Known limitations

* Wall-clock tests are environment-sensitive. Timing assertions use tolerances and are marked `slow`.
* Windows hard-stop behaviour is untested until Phase 4.

## 5. Phase 1 test suite

| Folder | Content |
|---|---|
| `tests/unit/` | parsing, acquisition and failure handling, quality/calendar/cleaning rules, returns and status rules, corporate actions, features and partitions, config and paths |
| `tests/integration/` | end-to-end pipeline on synthetic raw files (`tests/fixtures/synth.py`), reproducible rebuild, NSE evidence, CLI and diagnostics; optional live Yahoo test (`-m network`, needs `BAMA_NETWORK_TESTS=1`) |
| `tests/leakage/` | point-in-time (as-of) adjustment test (D-04 mandatory), future-perturbation test, target alignment, "data layer fits nothing" |

The fixtures are synthetic and contain injected anomalies. They are not market data.
