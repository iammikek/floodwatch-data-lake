"""Station list from the Environment Agency flood-monitoring circle search."""

from typing import Any, Dict, List, Optional, Tuple

from ingestion.clients.ea import EAClient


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


def list_stations(
    lat: float,
    lon: float,
    dist_km: int,
    bbox: Optional[str],
    client: EAClient,
) -> Dict[str, List[Dict[str, Any]]]:
    box = parse_bbox(bbox) if bbox else None
    raw = client.get_stations_near(lat, lon, dist_km)
    seen = set()
    items: List[Dict[str, Any]] = []
    for station in raw or []:
        notation = station.get("notation") or station.get("stationReference")
        if not notation or notation in seen:
            continue
        try:
            station_lat = float(station["lat"])
            station_lng = float(station["long"])
        except (KeyError, TypeError, ValueError):
            continue
        if box and not _inside(station_lat, station_lng, box):
            continue
        seen.add(notation)
        river = station.get("riverName") or None
        label = station.get("label") or notation
        items.append(
            {
                "notation": notation,
                "label": label,
                "river": river,
                "lat": station_lat,
                "long": station_lng,
                "gauges": _gauges(client, notation),
            }
        )
    items.sort(key=lambda row: (row["label"].lower(), row["notation"]))
    return {"items": items}
