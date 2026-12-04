# Agents

- lake-worker
  - Purpose: runs ingestion and backfill scripts
  - Entry points: ingestion/cli.py and ingestion/jobs/slice_runner.py
  - Storage: writes NDJSON to data/raw/** paths

- lake-api
  - Purpose: serves Data Lake endpoints for internal use
  - Entrypoint: api/main.py via Uvicorn
  - Health: GET /healthz

Updates on the Pi follow `.cursor/skills/update-lake`.

Notes
- External sources: Environment Agency Flood Monitoring (near-real-time) and Hydrology Time-Series archive (long retention)
- Date params: flood-monitoring uses YYYY-MM-DD (startdate/enddate); hydrology uses mineq-date/maxeq-date
- Empty gzip month files are treated as missing on resume (do not count as coverage)
- Storm catalogue: `GET /v1/storms`; hindcast predictions: `GET /v1/predictions?as_of=...`
- Founding place event: `place-2026-01-chandra-levels` (Jan–Feb 2026 Levels / Storm Chandra; A361 impassable)
- Storm volume (History): `GET /v1/storms/{id}/volume` — gauge-rise bathtub + A361 road strip; docs: `docs/place-lidar-volume.md`, `docs/accuracy-ladder.md`
- Historic warnings (History): `GET /v1/storms/{id}/warnings` — curated AfA435 issue rows; config: `api/config/storm_warnings.py`
- LiDAR DTM ingest: `python -m ingestion.cli ingest-lidar-dtm --place a361-muchelney --resolution 2m --extent core --resume`
- Finer DEM / HiPIMS prep: `… --resolution 1m --extent hotspot --resume`; status `GET /v1/places/{id}/dem`; docs: `docs/hipims-prep.md`

How to Start Collector
- Prereqs: Docker Desktop installed; running on macOS (Apple Silicon supported).
- Start worker and run hydrology backfill for a region:
  - FROM=YYYY-MM TO=YYYY-MM REGION=SOM MAX_STATIONS=1 MAX_MEASURES=1 ./scripts/run-collector.sh
- **Prediction corridor (4 gauges, A361 Muchelney):**
  - FROM=2022-01 TO=YYYY-MM ./scripts/run-corridor-backfill.sh
  - Docs: `docs/prediction-corridor-backfill.md`
- **Hydrology archive (mapped gauges only):**
  - `python -m ingestion.cli backfill-ea-hydrology-corridor --corridor a361-muchelney --from 2013-09 --to YYYY-MM --resume`
  - Mapping: `api/config/hydrology_measures.py` (Westonzoyland exact; Great Bow→Monks Leaze primary; Gaw→Thorney Mill proxy, exclude_from_analogue; Midelney optional / unmapped)
- Flood zone map overlays: need `data/curated/ea/SOM_fz2_3_simplified.geojson` (from normalized via `./scripts/build-flood-zones-simplified.sh`); inline API clips/caps for the viewport
- **Storm replay:**
  - `./scripts/replay-storms.sh`
- Alternative via Makefile:
  - FROM=YYYY-MM TO=YYYY-MM REGION=SOM make collector
  - FROM=2022-01 TO=YYYY-MM make corridor-backfill

Saved Data Format
- Path pattern: data/raw/ea/readings/{measure_id}/{YYYY}-{MM}.ndjson.gz
- Each line: NDJSON object with keys like @id, dateTime (UTC ISO-8601), value, measure.
- Stations and measures discovery outputs:
  - data/raw/ea/stations/*.ndjson.gz
  - data/raw/ea/measures/*.ndjson.gz

Failure & Restart
- Idempotent: re-running the same slice rewrites the same file deterministically.
- If interrupted: rerun the same command; use MAX_STATIONS/MAX_MEASURES to throttle.
- Network errors: the EA client retries with backoff; repeated 5xx will surface as errors.
- To inspect recent logs:
  - make logs-worker
