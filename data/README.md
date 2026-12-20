# data/ (default data directory; outside OneDrive, A-03)

| Path | Git | Content |
|---|---|---|
| `raw/yahoo/<download_id>/<SYMBOL>/` | ignored | Yahoo responses exactly as received; write-once |
| `raw/nse/manual/`, `raw/nse/bhavcopy/`, `raw/nse/indices/` | ignored | official NSE files supplied by you (never edited) |
| `raw/nse/corporate_actions/` | ignored | optional NSE corporate-action CSV exports |
| `processed/<build_id>/` | ignored | build outputs, reports, diagnostics (DATA_SCHEMA.md); write-once |
| `logs/` | ignored | transcripts of `scripts/phase1_run.*` |
| `synthetic/<stream_id>/` | ignored | Phase 2 synthetic streams (`bama-synth`): stream, ground truth, provenance; regenerable from seed + config (DATA_SCHEMA §6) |
| `manifests/*.jsonl` | ignored (local) | provenance: parameters, timestamps, row counts, hashes (no prices); a sanitized summary of the Phase 1 snapshot is published in `docs/PHASE_1_PROVENANCE.json` |

To keep data elsewhere, set `BAMA_DATA_DIR` (a OneDrive path is refused). Never edit files under `raw/`: builds
re-hash them against the manifest and stop if anything changed.
