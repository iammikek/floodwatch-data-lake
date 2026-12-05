# Data lake

**5 December 2026.** This lake is the data service for Stage, the Bristol and Somerset river display. Stage is a Laravel app. It calls this API over HTTP. The browser does not.

The service is live and near-live levels and warnings, compared with historic stage, for the places below. A yearly flood-chance band for a building or a climate window is not part of the service.

The contract for each route is [api-capabilities.md](api-capabilities.md). The written spec is [openapi-data-lake.yaml](openapi-data-lake.yaml).

## Places

**A361 at Muchelney.** Corridor id `a361-muchelney`, region `SOM`. The analogue uses Langport Great Bow (primary), Westonzoyland pumping station, and Midelney on the Isle. Gaw Bridge on the Parrett is kept for context and is excluded from the analogue until its live scale and the Thorney Mill archive scale match. The affected places are the Muchelney low lanes and the A361 East Lyng approach. `GET /v1/predictions?corridor=a361-muchelney` returns `clear`, `watch`, or `at_risk`.

**South Bristol to the coast.** Ashton, Nailsea, Clevedon, and Portishead. Colliters Brook at Ashton is the brook by South Liberty Lane. The Avon at Ashton Vale is two stations, the river stage and the downstream stage. The Avon at Bedminster is St John's Lane, upstream and downstream. Land Yeo at Wraxall is the valley through Tickenham. Congresbury Yeo at Iwood is the moor toward Yatton. `GET /v1/stations` can list these with a circle and a box. A `clear` / `watch` / `at_risk` call does not exist for this place yet. The Bristol Frome is north and east Bristol, outside this place.

## What returns data

- `GET /healthz`
- `GET /v1/stations`: Environment Agency stations inside a circle (`lat`, `long`, `dist` in kilometres). Optional `bbox` is `west,south,east,north`. Each station includes its gauges (`notation`, `parameter`, `qualifier`, `unit`). A station does not move once it is installed, so the list is kept as a file and the Agency is called only when that file is missing.
- `GET /v1/warnings`: current flood warnings. `region=SOM` or `region=BRI`.
- `GET /v1/measurements`: stage series from the monthly files on disk.
- `GET /v1/predictions` and `GET /v1/predictions/corridors`: the Muchelney analogue only.
- `GET /v1/polygons` and `GET /v1/polygons/tiles/...`: curated flood zones and rivers-and-sea extents.
- `GET /v1/storms` and the storm warning and volume routes: past storms, where the curated files and LiDAR tiles are on disk.
- `GET /v1/places/a361-muchelney/dem`: whether the elevation tiles are present. It does not return the raster.

`GET /v1/rainfall`, `GET /v1/forecast`, `GET /v1/retrieve-context`, and `POST /v1/jobs/backfill` respond and do not read a source.

## How it runs

Python 3.11 and FastAPI. Readings, polygons, and elevation tiles are files under `data/raw` and `data/curated`. The cache and the rate limit are in the API process. When `LAKE_API_TOKEN` is set, `/v1` requires that bearer token. Postgres, object storage, and a job runner are not in use.

## Parked

A freight product (fleet safe-to-pass, vehicle wading limits, route scoring, and an agent that retrieves context) is parked. There is no payer for it. HiPIMS, a depth-over-road solver, stays a deferred experiment in [ROADMAP.md](ROADMAP.md) and is not part of that freight product.
