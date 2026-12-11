# API capabilities

**Examined:** 2 December 2026, from `api/main.py` and the route modules. Version string on the app is `0.1.0`.

The API serves one place. The corridor and the place id are both `a361-muchelney` (A361 Muchelney, region `SOM`). Regions accepted on other routes are `BRI`, `SOM`, `DOR`, `DEV`, and `CON`.

`/healthz` is open. Every `/v1` route checks `LAKE_API_TOKEN` when that variable is set, and stays open when it is empty. Measurements, warnings, polygons, and stations send `ETag`, `Cache-Control`, and rate-limit headers.

## Live read

These are the calls a page can make for the Levels as they are now.

| Method and path | What it returns |
| --- | --- |
| `GET /healthz` | `status`, `version`, `time`. |
| `GET /v1/warnings` | Current Environment Agency flood warnings, fetched on the request. `region=SOM` searches the Somerset centre. `county` is the alternative. `min_severity` defaults to 3 (Flood Alert and above; 1 is Severe Flood Warning). `since` is accepted and used in the cache key. Geometry is filled when `data/raw/ea/flood_areas/{region}.geojson` is on disk. |
| `GET /v1/stations` | Stations from flood-monitoring inside a circle (`lat`, `long`, `dist` in kilometres, 1 to 200). Optional `bbox` is `west,south,east,north` and drops stations outside that rectangle after the circle returns. Each item is `notation`, `label`, `river`, `lat`, `long`, and `gauges`. A gauge is `notation`, `parameter`, `qualifier`, and `unit`. A station does not move once it is installed, so the list for that circle and box is kept as a file under `data/curated/station_lists`. The station list is saved and returned before any gauge call. Gauges are written into that same file as they arrive, several at a time. `gauges_pending` is true until every station has been asked. A station whose gauges fail stays in the file and is tried again. A finished list is kept in memory for `STATIONS_TTL` (default 6 hours). An unfinished list is not, so the next read sees gauges that have arrived. Delete the file to fetch the catalogue again. |
| `GET /v1/measurements` | Stage series from `data/raw/ea/readings/{measure_id}/{YYYY}-{MM}.ndjson.gz`. Query: `measure_id`, `from`, `to` (default the last day), `aggregate` of `raw`, `hour`, or `day`, `page`, `limit` (default 500). `station_id` labels the station. `bbox` only checks that one station and returns an empty series when it sits outside. An unknown file yields an empty series, not an error. |
| `GET /v1/predictions?corridor=a361-muchelney` | `floodwatch.prediction.v1`. Verdict `clear`, `watch`, or `at_risk`, with label, hours to impact, confidence, summary, drivers, affected areas (Muchelney low lanes, A361 East Lyng approach), and a dispatch line. Method is `historic_analogue_v1` over the gauge files, primary gauge Langport Great Bow (`52230-level-stage-i-15_min-m`). `history_days` is 7 to 400, default 120. `as_of` replays a past instant. `observables.rainfallUpstreamMm` is always an empty list. |
| `GET /v1/predictions/corridors` | The one corridor: id, label, region. |
| `GET /v1/polygons` | Curated flood zones or RSE polygons. `dataset` is `flood_zones` or `rse`. `region` is required. RSE `scenario` is one of `defended_1in100_1in200`, `undefended_1in100_1in200`, `defended_1in1000`, `undefended_1in1000`. `format` is `simplified` or `normalized`. Without `inline`, the body is metadata and a file path. `inline=true` requires a small `bbox` and returns the features inside it. Files come from `data/curated`, or from `REMOTE_BASE_URL` when the local file is missing. |
| `GET /v1/polygons/tiles/{dataset}/{z}/{x}/{y}` | The same polygons, clipped to one map tile. |

The corridor gauges named in config are Langport Great Bow, Westonzoyland pumping station, Gaw Bridge on the Parrett (map context only, excluded from the analogue), and Midelney on the Isle.

## History read

These answer a past storm. They need the curated catalogue, and the volume route needs LiDAR tiles on disk.

| Method and path | What it returns |
| --- | --- |
| `GET /v1/storms` | Eight curated storms. Optional `corridor`. `volume_compare=true` returns the ordered subset used for volume comparison. |
| `GET /v1/storms/{storm_id}` | One storm record. |
| `GET /v1/storms/{storm_id}/warnings` | Curated AfA435 warning evidence for that storm, or `available: false`. |
| `GET /v1/storms/{storm_id}/volume` | A bathtub volume: the storm outline against a LiDAR DTM. `place` defaults to the storm corridor. `resolution` is `auto`, `1m`, or `2m`. |
| `GET /v1/places/a361-muchelney/dem` | Whether 1 m and 2 m DTM tiles are present, the preferred resolution, the place extents, and any HiPIMS pilot note. It does not return the raster. |

Storm ids in the catalogue: `eval-2014-01`, `place-2014-01-onset`, `place-2019-11`, `place-2020-02-ciara`, `eval-2020-02`, `place-2023-01`, `place-2026-01-chandra-levels`, `eval-stable-summer`.

## Empty shells

These routes respond, and they do not read a forecast or start work.

| Method and path | What it returns |
| --- | --- |
| `GET /v1/rainfall` | An empty `series`. The provenance names `haduk_grid_daily`. No grid is loaded. |
| `GET /v1/forecast` | An empty `days` list for the region. |
| `GET /v1/retrieve-context` | Empty `signals` and `snippets`. |
| `POST /v1/jobs/backfill` | HTTP 202 and a fixed `job_id` of `job-0001`. No job is queued. |

## What a live Levels page can call

Warnings, stations, measurements, the Muchelney prediction, and the polygon layers are implemented. Warnings need the Pi to reach the Environment Agency on each refresh. Stations are a file, written the first time that circle and box is asked for. Measurements, the prediction, and the polygons need the files already pushed onto the disk.

Rainfall in millimetres, visibility, and gusts are not on this API. The rainfall and forecast routes are placeholders. A sky reading would be a new source.

## Where this API can add value

Noted 5 December 2026, after `data/raw` and `data/curated` were copied to the Pi. The newest Langport Great Bow month in that copy is `2026-09`. `GET /v1/measurements` defaults `from` to the last 24 hours, so a call with no dates returns an empty series. That empty series is a missing month, not a low river.

The value is in routes a caller cannot make today, not in more empty shells.

1. **A latest reading.** `EAClient.get_readings` already calls flood-monitoring and no route uses it. Add `GET /v1/measurements/latest?measure_id=` which returns the newest point and its time. History stays on the month files. "Now" comes from the Environment Agency. Until that exists, also return the last row of the newest file with its timestamp, so a caller can see September rather than an empty day.
2. **Warning outlines on the route that already exists.** `GET /v1/warnings` attaches geometry when `data/raw/ea/flood_areas/{region}.geojson` is present. Those files were not in the copy. Ingest `SOM` and `BRI`. No new route.
3. **One place document for Muchelney.** Verdict, latest point for each of the four gauges, and current Somerset warnings are three calls and can disagree in time. `GET /v1/places/a361-muchelney` should return them as one document with one `as_of`. The dem route at that path only reports whether LiDAR tiles exist.
4. **Leave the empty routes empty.** Rainfall, forecast, retrieve-context, and the backfill job look like capabilities. They do not read a source. Do not dress the empty body as a result.
5. **Do not put Gaw Bridge into the analogue yet.** Its 2026 flood-monitoring series and the Thorney Mill hydrology proxy are different scales. The exclusion is correct. Reconciling the scale is the change that would let it count.
6. **South Bristol to the coast is a second place, not a filter on Muchelney.** The ride is Ashton, then Nailsea, Clevedon, and Portishead. Colliters Brook at Ashton (`53137-level-stage-i-15_min-m`) is the brook by South Liberty Lane. The Avon at Ashton Vale (`53184`) and Bedminster (`E6480`, `E6487`) is the river it meets. Land Yeo at Wraxall (`E7048-level-stage-i-15_min-m`) is the valley through Tickenham toward Clevedon. Congresbury Yeo at Iwood (`52204-level-stage-i-15_min-m`) is the moor route toward Yatton. Live warnings for `BRI`, which reaches this coast, and a latest reading can be served for those gauges. A flooded lane on Nailsea Moor, the Gordano rhynes, or the Clevedon outfall often has no gauge of its own. The warning and the nearest of these levels are the signal. A `clear` / `watch` / `at_risk` verdict cannot be made yet. These files run only from January 2026 into March, and Colliters Brook only to July 2026. The Bristol Frome is north and east Bristol, not this ride.
