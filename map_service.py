"""Runtime map model: loads building data from the database into grids
and a transition graph, and answers walkability and routing queries.

Cell values match backend/mall_layout.py: 0 = walkable, 1 = wall,
2 = stairs, 3 = elevator, 4 = area-blocked (shop interior, set at load time).
"""

from collections import deque
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

WALKABLE, WALL, STAIRS, ELEVATOR, AREA_BLOCKED = 0, 1, 2, 3, 4
BLOCKED = frozenset({"store", "food", "gym", "entertainment", "facility"})


class MapModel:
    """Holds one building's floor grids, area metadata, and the graph of
    stairs/elevator connections between floors."""

    def __init__(self) -> None:
        self.floors: List[Dict[str, Any]] = []
        self.grids: Dict[str, np.ndarray] = {}
        self.areas_by_floor: Dict[str, List[Dict[str, Any]]] = {}
        self.transition_graph: Dict[Tuple[str, int, int], List[Tuple[Tuple[str, int, int], str]]] = {}
        self.route_config: Dict[str, float] = {}

    def load_from_dict(self, data: Dict[str, Any]) -> None:
        """Load a building document (as produced by mall_layout.build_building_data
        or read back from the database) into grids, areas, and transitions."""
        self.floors = data.get("floors", [])
        self.route_config = {k: float(v) for k, v in data.get("route_config", {}).items()}
        self.grids.clear()
        self.areas_by_floor.clear()
        for floor in self.floors:
            fid = floor["id"]
            self.grids[fid] = np.array(floor["grid"], dtype=np.int32)
            self.areas_by_floor[fid] = floor.get("areas", [])
        self._apply_shop_perimeter_walls()
        self._block_areas()
        self._build_transitions(data.get("transitions", []))

    def _apply_shop_perimeter_walls(self) -> None:
        """Force a solid wall around each shop footprint with exactly one
        door cell, regardless of what the stored grid contains. Acts as a
        safety net if grid data in the database becomes stale or inconsistent."""
        for fid, areas in self.areas_by_floor.items():
            g = self.grids.get(fid)
            if g is None:
                continue
            rows, cols = g.shape
            for area in areas:
                if str(area.get("kind", "")).lower() not in BLOCKED:
                    continue
                foot, door = area.get("footprint"), area.get("door")
                if not foot or not door:
                    continue
                x, y, w, h = int(foot["x"]), int(foot["y"]), int(foot["w"]), int(foot["h"])
                dr, dc = int(door["row"]), int(door["col"])
                x2, y2 = min(cols - 1, x + w - 1), min(rows - 1, y + h - 1)
                for c in range(x, x2 + 1):              # top + bottom walls
                    for yy in (y, y2):
                        g[yy, c] = WALKABLE if (yy, c) == (dr, dc) else WALL
                for r in range(y + 1, y2):              # left + right walls
                    for xx in (x, x2):
                        g[r, xx] = WALL
                g[dr, dc] = WALKABLE                    # the single doorway

    def _block_areas(self) -> None:
        """Mark every shop's interior rectangle as area-blocked so routing
        treats shop floor space as non-walkable, leaving only the doorway open."""
        for fid, areas in self.areas_by_floor.items():
            g = self.grids.get(fid)
            if g is None:
                continue
            rows, cols = g.shape
            for area in areas:
                if str(area.get("kind", "")).lower() not in BLOCKED:
                    continue
                for rect in area.get("rects", []):
                    x0, y0 = max(0, int(rect["x"])), max(0, int(rect["y"]))
                    x1, y1 = min(cols, x0 + int(rect["w"])), min(rows, y0 + int(rect["h"]))
                    for r in range(y0, y1):
                        for c in range(x0, x1):
                            if g[r, c] not in (STAIRS, ELEVATOR):
                                g[r, c] = AREA_BLOCKED

    def _build_transitions(self, transitions: List[Dict[str, Any]]) -> None:
        """Build a graph connecting stairs/elevator nodes across floors so
        the pathfinder can move between them in either direction."""
        self.transition_graph.clear()
        for t in transitions:
            nodes = [
                (n["floor_id"], int(n["y"]), int(n["x"]))
                for n in t.get("nodes", [])
                if n.get("floor_id") is not None
            ]
            t_type = t.get("type", "stairs")
            for i in range(len(nodes)):
                for j in range(i + 1, len(nodes)):
                    a, b = nodes[i], nodes[j]
                    self.transition_graph.setdefault(a, []).append((b, t_type))
                    self.transition_graph.setdefault(b, []).append((a, t_type))

    def get_grid(self, floor_id: str) -> np.ndarray:
        """Return the grid for a floor, or an empty array if unknown."""
        return self.grids.get(floor_id, np.array([]))

    def is_walkable(self, floor_id: str, row: int, col: int) -> bool:
        """Return whether a cell exists and is neither a wall nor area-blocked."""
        g = self.grids.get(floor_id)
        if g is None or not (0 <= row < g.shape[0] and 0 <= col < g.shape[1]):
            return False
        return int(g[row, col]) not in (WALL, AREA_BLOCKED)

    def get_cell_type(self, floor_id: str, row: int, col: int) -> Optional[int]:
        """Return the raw cell value at a position, or None if out of bounds."""
        g = self.grids.get(floor_id)
        if g is None or not (0 <= row < g.shape[0] and 0 <= col < g.shape[1]):
            return None
        return int(g[row, col])

    def routing_anchor(self, floor_id: str, row: int, col: int) -> Optional[Tuple[int, int]]:
        """Resolve a clicked point to the nearest walkable cell using a
        breadth-first search, so a click anywhere inside a shop resolves to
        a usable routing point near its doorway. Returns None if the point
        is out of bounds or sits on a wall with no walkable neighbor."""
        if self.is_walkable(floor_id, row, col):
            return row, col
        g = self.grids.get(floor_id)
        if g is None:
            return None
        rows, cols = g.shape
        if not (0 <= row < rows and 0 <= col < cols) or int(g[row, col]) == WALL:
            return None
        seen, q = {(row, col)}, deque([(row, col)])
        while q:
            r, c = q.popleft()
            if self.is_walkable(floor_id, r, c):
                return r, c
            for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                nr, nc = r + dr, c + dc
                if (nr, nc) in seen or not (0 <= nr < rows and 0 <= nc < cols):
                    continue
                if int(g[nr, nc]) == WALL:
                    continue
                seen.add((nr, nc))
                q.append((nr, nc))
        return None

    def get_transition_neighbors(
        self, node: Tuple[str, int, int], avoid_stairs: bool, prefer_elevator: bool
    ) -> List[Tuple[Tuple[str, int, int], float, str]]:
        """Return reachable stairs/elevator nodes from the given node, with a
        cost penalty for taking stairs or an elevator over walking, and an
        extra discount on the elevator when prefer_elevator is set."""
        out = []
        for nxt, t_type in self.transition_graph.get(node, []):
            if avoid_stairs and t_type == "stairs":
                continue
            cost = 1.0 + (2.0 if t_type == "stairs" else 2.4 if t_type == "elevator" else 0.0)
            if prefer_elevator and t_type == "elevator":
                cost -= 0.8
            out.append((nxt, max(0.8, cost), t_type))
        return out
