from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from api.deps import get_ea_client, rate_limiter, stations_ttl
from api.models import LiveStation
from api.services.stations import list_stations, load_station_catalogue, parse_bbox, save_station_catalogue
from api.utils.cache import cache_get, cache_set
from ingestion.clients.ea import EAClient

router = APIRouter()


@router.get("/v1/stations", response_model=Dict[str, List[LiveStation]])
def get_stations(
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
    Each station includes its gauges. A station does not move once it
    is installed, so the list is kept as a file and the Agency is
    called only when that file is missing.
    """
    key = f"stations:{lat}:{long}:{dist}:{bbox or ''}"
    ttl = stations_ttl()
    cached = cache_get(key)
    if cached is None:
        try:
            if bbox:
                parse_bbox(bbox)
            cached = load_station_catalogue(lat, long, dist, bbox)
            if cached is None:
                cached = list_stations(lat, long, dist, bbox, ea)
                save_station_catalogue(lat, long, dist, bbox, cached)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        cache_set(key, cached, ttl=ttl)
    cnt = len(cached.get("items") or [])
    etag = f"W/{hash((key, cnt))}"
    headers = {
        "ETag": etag,
        "Cache-Control": f"public, max-age={ttl}",
        "X-RateLimit-Limit": str(rl["limit"]),
        "X-RateLimit-Remaining": str(rl["remaining"]),
        "X-RateLimit-Reset": str(rl["reset"]),
    }
    return JSONResponse(content=jsonable_encoder(cached), headers=headers)
