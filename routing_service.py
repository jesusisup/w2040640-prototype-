"""Computes a route between a start point, an ordered list of stops, and an
end point, possibly spanning multiple floors via stairs or the elevator."""

# Sources used to implement the routing service :https://www.redblobgames.com/pathfinding/a-star/implementation.py

from typing import Any, Dict, List

from backend.map_service import STAIRS, ELEVATOR, MapModel
from backend.pathfinding import Node, astar_multi_floor


def _make_neighbors(model: MapModel, allow_transitions: bool):
    """Build a neighbor function for the A* search. Walking moves cost 1.0;
    stairs/elevator moves are only offered when allow_transitions is set,
    which is true exactly when the two route points are on different floors."""
    def iter_neighbors(node: Node, avoid_stairs: bool, prefer_elevator: bool):
        fid, row, col = node
        if model.get_grid(fid).size:
            for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                nr, nc = row + dr, col + dc
                if not model.is_walkable(fid, nr, nc):
                    continue
                ct = model.get_cell_type(fid, nr, nc)
                if not allow_transitions and ct in (STAIRS, ELEVATOR):
                    continue
                if avoid_stairs and ct == STAIRS:
                    continue
                yield (fid, nr, nc), 1.0, "walk"
        for nxt, cost, t_type in model.get_transition_neighbors(node, avoid_stairs, prefer_elevator):
            if avoid_stairs and t_type != "elevator":
                continue
            yield nxt, cost, t_type

    return iter_neighbors


def _anchor(model: MapModel, p: Dict[str, Any]) -> Node:
    """Validate and snap a requested point to a usable routing node. Rejects
    stairs and elevator cells as endpoints, and snaps points inside a shop
    interior to the nearest walkable cell via MapModel.routing_anchor."""
    fid, row, col = p["floor_id"], int(p["row"]), int(p["col"])
    ct = model.get_cell_type(fid, row, col)
    if ct in (STAIRS, ELEVATOR):
        raise ValueError("Cannot set start, stop, or destination on stairs or elevator.")
    pt = model.routing_anchor(fid, row, col)
    if pt is None:
        raise ValueError(f"Point ({row}, {col}) on {fid} is not reachable.")
    ar, ac = pt
    if model.get_cell_type(fid, ar, ac) in (STAIRS, ELEVATOR):
        raise ValueError("Cannot set start, stop, or destination on stairs or elevator.")
    return fid, ar, ac


def compute_route(
    model: MapModel,
    start: Dict[str, Any],
    end: Dict[str, Any],
    stops: List[Dict[str, Any]],
    avoid_stairs: bool = False,
) -> Dict[str, Any]:
    """Compute the full route as a sequence of segments, one per leg between
    consecutive points (start to first stop, between stops, last stop to
    end). Raises ValueError if any point is unusable or no path exists
    between two consecutive points."""
    points = [_anchor(model, start)] + [_anchor(model, s) for s in stops] + [_anchor(model, end)]
    segments: List[List[Node]] = []

    for i in range(len(points) - 1):
        cross_floor = points[i][0] != points[i + 1][0]
        seg = astar_multi_floor(
            points[i], points[i + 1], model.is_walkable,
            _make_neighbors(model, cross_floor),
            avoid_stairs=avoid_stairs,
            prefer_elevator=avoid_stairs and cross_floor,
        )
        if not seg:
            raise ValueError(f"No route between point {i + 1} and {i + 2}.")
        segments.append(seg)

    steps = sum(len(s) - 1 for s in segments)
    cfg = model.route_config
    eta = steps * float(cfg.get("meters_per_cell", 1.0)) / max(0.1, float(cfg.get("walking_speed_mps", 1.2)))

    return {
        "segments": [[{"floor_id": f, "row": r, "col": c} for f, r, c in s] for s in segments],
        "eta_seconds": eta,
    }
