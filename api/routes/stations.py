from typing import Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from api.deps import get_ea_client, rate_limiter, stations_ttl
from api.models import StationList
from api.services.stations import fill_gauges, open_station_catalogue, parse_bbox
from api.utils.cache import cache_get, cache_set
from ingestion.clients.ea import EAClient

router = APIRouter()


@router.get("/v1/stations", response_model=StationList)
def get_stations(
    background: BackgroundTasks,
    lat: float = Query(..., ge=-90, le=90),
    long: float = Query(..., ge=-180, le=180),
    dist: int = Query(..., ge=1, le=200),
    bbox: Optional[str] = None,
    rl: Dict[str, int] = Depends(rate_limiter),
    ea: EAClient = Depends(get_ea_client),
):
    """Stations inside a circle, optionally clipped to a map box.

    The Agency takes a centre and a radius, not a rectangle. `bbox` is
    west,south,east,north and is applied after the circle comes back.
    The station list is saved and returned before the gauge calls.
    Gauges are written into that same file as they arrive. `gauges_pending`
    is true until every station has been asked. A failed gauge stays in
    the file and is tried again. A finished list is kept in memory for
    `STATIONS_TTL`. An unfinished list is not, so the next read sees
    gauges that have arrived.
    """
    key = f"stations:{lat}:{long}:{dist}:{bbox or ''}"
    ttl = stations_ttl()
    cached = cache_get(key)
    if cached is None:
        try:
            if bbox:
                parse_bbox(bbox)
            opened = open_station_catalogue(lat, long, dist, bbox, ea)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        pending = bool(opened["pending"])
        cached = {"items": opened["items"], "gauges_pending": pending}
        if pending:
            background.add_task(fill_gauges, lat, long, dist, bbox, ea)
        else:
            cache_set(key, cached, ttl=ttl)
    gauges = sum(len(item.get("gauges") or []) for item in cached.get("items") or [])
    fresh_for = 0 if cached.get("gauges_pending") else ttl
    etag = f"W/{hash((key, len(cached.get('items') or []), gauges, bool(cached.get('gauges_pending'))))}"
    headers = {
        "ETag": etag,
        "Cache-Control": f"public, max-age={fresh_for}",
        "X-RateLimit-Limit": str(rl["limit"]),
        "X-RateLimit-Remaining": str(rl["remaining"]),
        "X-RateLimit-Reset": str(rl["reset"]),
    }
    return JSONResponse(content=jsonable_encoder(cached), headers=headers)
