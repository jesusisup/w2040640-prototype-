"""FastAPI application exposing the building, floor, and routing endpoints
used by the desktop client."""
#  sources used to implement the application https://fastapi.tiangolo.com/tutorial/body/

from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.database import get_building, get_floor, list_buildings, load_building_map_data
from backend.mall_layout import LAYOUT_VERSION
from backend.map_service import MapModel
from backend.routing_service import compute_route
from backend.seed import seed_if_empty

app = FastAPI(title="Indoor Navigation API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RoutePoint(BaseModel):
    """A single point on a floor grid, used for a route's start, stop, or end."""

    floor_id: str
    row: int
    col: int


class RouteRequest(BaseModel):
    """Request body for the route-finding endpoint."""

    start: RoutePoint
    end: RoutePoint
    stops: List[RoutePoint] = Field(default_factory=list)
    avoid_stairs: bool = False


@app.on_event("startup")
def on_startup() -> None:
    seed_if_empty()


@app.get("/api/health")
def health() -> Dict[str, Any]:
    """Return the back-end's health status, including the layout version."""
    return {"status": "ok", "layout_version": LAYOUT_VERSION}


@app.get("/api/buildings")
def api_list_buildings() -> List[Dict[str, Any]]:
    """List every building known to the database."""
    return list_buildings()


@app.get("/api/buildings/{building_id}")
def api_get_building(building_id: int) -> Dict[str, Any]:
    """Return one building's metadata, floor list, and transitions."""
    building = get_building(building_id)
    if building is None:
        raise HTTPException(status_code=404, detail="Building not found")
    return building


@app.get("/api/buildings/{building_id}/floors/{floor_id}")
def api_get_floor(building_id: int, floor_id: str) -> Dict[str, Any]:
    """Return one floor's grid and areas, with shop walls and interiors
    normalized through MapModel before being sent to the client."""
    data = load_building_map_data(building_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Building not found")
    model = MapModel()
    model.load_from_dict(data)
    floor = get_floor(building_id, floor_id)
    if floor is None:
        raise HTTPException(status_code=404, detail="Floor not found")
    floor["grid"] = model.get_grid(floor_id).tolist()
    return floor


@app.post("/api/buildings/{building_id}/route")
def api_compute_route(building_id: int, body: RouteRequest) -> Dict[str, Any]:
    """Compute a route for the given building and return it as floor-by-floor
    segments. Returns HTTP 400 if any point is invalid or no path exists."""
    data = load_building_map_data(building_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Building not found")

    model = MapModel()
    model.load_from_dict(data)

    try:
        return compute_route(
            model,
            start=body.start.model_dump(),
            end=body.end.model_dump(),
            stops=[s.model_dump() for s in body.stops],
            avoid_stairs=body.avoid_stairs,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
