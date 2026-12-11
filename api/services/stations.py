"""Station list from the Environment Agency flood-monitoring circle search."""

import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ingestion.clients.ea import EAClient

# The station list is saved before any gauge call, so a slow gauge does not
# hide the stations. Gauges are written into the same file as they arrive.
# Several run at once. A station that fails stays pending and is tried again.
GAUGE_WORKERS = 6
GAUGE_TIMEOUT_S = 20.0
GAUGE_RETRIES = 1


def parse_bbox(bbox: str) -> Tuple[float, float, float, float]:
    """Return west, south, east, north. Raises ValueError when the box is unusable."""
    parts = [p.strip() for p in (bbox or "").split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must be west,south,east,north")
    try:
        west, south, east, north = (float(p) for p in parts)
    except ValueError as exc:
        raise ValueError("bbox must be west,south,east,north") from exc
    if west >= east or south >= north:
        raise ValueError("bbox must be west,south,east,north")
    if not (-180 <= west <= 180 and -180 <= east <= 180):
        raise ValueError("bbox longitude out of range")
    if not (-90 <= south <= 90 and -90 <= north <= 90):
        raise ValueError("bbox latitude out of range")
    return west, south, east, north


def _inside(lat: float, lng: float, box: Tuple[float, float, float, float]) -> bool:
    west, south, east, north = box
    return west <= lng <= east and south <= lat <= north


def _text(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value
    return None


def _gauges(client: EAClient, station_notation: str) -> List[Dict[str, Any]]:
    raw = client.get_measures(station=station_notation) or []
    seen = set()
    gauges: List[Dict[str, Any]] = []
    for measure in raw:
        notation = _text(measure.get("notation"))
        if not notation or notation in seen:
            continue
        seen.add(notation)
        gauges.append(
            {
                "notation": notation,
                "parameter": _text(measure.get("parameter")),
                "qualifier": _text(measure.get("qualifier")),
                "unit": _text(measure.get("unitName")),
            }
        )
    gauges.sort(key=lambda row: row["notation"])
    return gauges


def catalogue_path(lat: float, lon: float, dist_km: int, bbox: Optional[str]) -> Path:
    """One file per circle and box. A station does not move once it is installed."""
    box = (bbox or "none").replace(",", "_")
    raw = f"{lat}_{lon}_{dist_km}_{box}"
    safe = re.sub(r"[^0-9A-Za-z._-]", "_", raw)
    root = Path(os.getenv("STATIONS_DIR", "data/curated/station_lists"))
    return root / f"{safe}.json"


_jobs: set[str] = set()
_jobs_lock = threading.Lock()


def _read_catalogue(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    items = data.get("items")
    if not isinstance(items, list):
        return None
    pending = data.get("pending")
    if not isinstance(pending, list):
        pending = []
    return {"items": items, "pending": pending}


def load_station_catalogue(
    lat: float, lon: float, dist_km: int, bbox: Optional[str]
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    saved = _read_catalogue(catalogue_path(lat, lon, dist_km, bbox))
    if saved is None or saved["pending"]:
        return None
    return {"items": saved["items"]}


def save_station_catalogue(
    lat: float,
    lon: float,
    dist_km: int,
    bbox: Optional[str],
    payload: Dict[str, List[Dict[str, Any]]],
) -> None:
    path = catalogue_path(lat, lon, dist_km, bbox)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "items": payload["items"],
    }
    pending = payload.get("pending") or []
    if pending:
        body["pending"] = pending
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(body))
    tmp.replace(path)


def _row(station: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    notation = station.get("notation") or station.get("stationReference")
    if not notation:
        return None
    try:
        station_lat = float(station["lat"])
        station_lng = float(station["long"])
    except (KeyError, TypeError, ValueError):
        return None
    river = station.get("river")
    if river is None:
        river = station.get("riverName") or None
    label = station.get("label") or notation
    return {
        "notation": notation,
        "label": label,
        "river": river if isinstance(river, str) and river else None,
        "lat": station_lat,
        "long": station_lng,
    }


def _measures_client(client: Any) -> Tuple[Any, bool]:
    """A real Agency client is not safe to share across threads."""
    if not isinstance(client, EAClient):
        return client, False
    copy = EAClient(
        base_url=client.base_url,
        timeout=min(float(client.timeout), GAUGE_TIMEOUT_S),
        retries=min(int(client.retries), GAUGE_RETRIES),
    )
    return copy, True


def _fetch_one(client: Any, row: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    notation = row["notation"]
    measures, close = _measures_client(client)
    print(f"stations: gauges {notation}", flush=True)
    try:
        gauges = _gauges(measures, notation)
    except Exception as exc:
        print(f"stations: gauges {notation} failed: {exc}", flush=True)
        return None, row
    finally:
        if close:
            measures.close()
    print(f"stations: gauges {notation} {len(gauges)}", flush=True)
    return {**row, "gauges": gauges}, row


def _sort_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows.sort(key=lambda row: ((row.get("label") or "").lower(), row.get("notation") or ""))
    return rows


def _show(items: List[Dict[str, Any]], pending: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    shown: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        notation = item.get("notation")
        if not notation or notation in seen:
            continue
        seen.add(notation)
        shown.append({**item, "gauges": item.get("gauges") or []})
    for row in pending:
        notation = row.get("notation")
        if not notation or notation in seen:
            continue
        seen.add(notation)
        shown.append({**row, "gauges": []})
    return _sort_rows(shown)


def _fetch_gauges(
    client: Any,
    pending: List[Dict[str, Any]],
    record: Optional[Callable[[Optional[Dict[str, Any]], Dict[str, Any]], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if not pending:
        return [], []
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    workers = min(GAUGE_WORKERS, len(pending))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_fetch_one, client, row) for row in pending]
        for future in as_completed(futures):
            item, row = future.result()
            if record is not None:
                record(item, row)
            if item is None:
                failed.append(row)
            else:
                done.append(item)
    return done, failed


def open_station_catalogue(
    lat: float,
    lon: float,
    dist_km: int,
    bbox: Optional[str],
    client: EAClient,
) -> Dict[str, Any]:
    """Stations for the circle, saved before any gauge call.

    Rows in `pending` are already on the list and still need gauges.
    """
    box = parse_bbox(bbox) if bbox else None
    path = catalogue_path(lat, lon, dist_km, bbox)
    saved = _read_catalogue(path)
    if saved and not saved["pending"]:
        return {"items": saved["items"], "pending": []}
    if saved and saved["pending"]:
        pending = [row for row in saved["pending"] if isinstance(row, dict) and row.get("notation")]
        items = [row for row in saved["items"] if isinstance(row, dict)]
        return {"items": _show(items, pending), "pending": pending}

    pending: List[Dict[str, Any]] = []
    seen = set()
    raw = client.get_stations_near(lat, lon, dist_km)
    for station in raw or []:
        row = _row(station)
        if row is None or row["notation"] in seen:
            continue
        if box and not _inside(row["lat"], row["long"], box):
            continue
        seen.add(row["notation"])
        pending.append(row)
    _sort_rows(pending)
    save_station_catalogue(lat, lon, dist_km, bbox, {"items": [], "pending": pending})
    return {"items": _show([], pending), "pending": pending}


def fill_gauges(
    lat: float,
    lon: float,
    dist_km: int,
    bbox: Optional[str],
    client: EAClient,
) -> None:
    """Fetch gauges for stations already saved, and write each one as it arrives."""
    path = catalogue_path(lat, lon, dist_km, bbox)
    key = str(path)
    with _jobs_lock:
        if key in _jobs:
            return
        _jobs.add(key)
    try:
        saved = _read_catalogue(path)
        if not saved or not saved["pending"]:
            return
        state: Dict[str, List[Dict[str, Any]]] = {
            "items": [row for row in saved["items"] if isinstance(row, dict)],
            "pending": [row for row in saved["pending"] if isinstance(row, dict) and row.get("notation")],
        }
        lock = threading.Lock()

        def record(item: Optional[Dict[str, Any]], row: Dict[str, Any]) -> None:
            with lock:
                notation = row.get("notation")
                state["pending"] = [stored for stored in state["pending"] if stored.get("notation") != notation]
                if item is not None:
                    state["items"] = [stored for stored in state["items"] if stored.get("notation") != notation]
                    state["items"].append(item)
                else:
                    state["pending"].append(row)
                _sort_rows(state["items"])
                _sort_rows(state["pending"])
                save_station_catalogue(
                    lat,
                    lon,
                    dist_km,
                    bbox,
                    {"items": state["items"], "pending": state["pending"]},
                )

        _fetch_gauges(client, list(state["pending"]), record)
    finally:
        with _jobs_lock:
            _jobs.discard(key)
