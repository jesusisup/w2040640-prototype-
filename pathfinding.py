"""A* pathfinding over a 4-connected grid that may span multiple floors,
where stairs and elevator cells act as edges between floor graphs."""
# Sources used to implement the A* algorithm :https://www.datacamp.com/tutorial/a-star-algorithm 
# https://github.com/luke-feeney1/Application-of-Data-Structures-Algorithms/blob/main/Group-15-Assignment-2.ipynb
import heapq
from typing import Callable, Dict, Iterable, List, Optional, Tuple

Node = Tuple[str, int, int]  # (floor_id, row, col)


def _heuristic(a: Node, b: Node, floor_gap: float = 6.0) -> float:
    """Manhattan distance, plus a fixed penalty when the two nodes are on
    different floors, used to keep the search admissible across floor changes."""
    penalty = 0.0 if a[0] == b[0] else floor_gap
    return abs(a[1] - b[1]) + abs(a[2] - b[2]) + penalty


def astar_multi_floor(
    start: Node,
    end: Node,
    is_walkable: Callable[[str, int, int], bool],
    iter_neighbors: Callable[[Node, bool, bool], Iterable[Tuple[Node, float, str]]],
    avoid_stairs: bool = False,
    prefer_elevator: bool = False,
) -> Optional[List[Node]]:
    """Find the lowest-cost path from start to end. Returns the path as a
    list of nodes including both endpoints, or None if no path exists or
    either endpoint is not walkable."""
    if not is_walkable(start[0], start[1], start[2]) or not is_walkable(end[0], end[1], end[2]):
        return None

    open_set: List[Tuple[float, Node]] = [(0.0, start)]
    came_from: Dict[Node, Optional[Node]] = {start: None}
    g_score: Dict[Node, float] = {start: 0.0}

    while open_set:
        _, current = heapq.heappop(open_set)
        if current == end:
            path: List[Node] = []
            while current is not None:
                path.append(current)
                current = came_from[current]
            path.reverse()
            return path

        for neighbor, step_cost, _ in iter_neighbors(current, avoid_stairs, prefer_elevator):
            tentative_g = g_score[current] + step_cost
            if neighbor not in g_score or tentative_g < g_score[neighbor]:
                came_from[neighbor] = current
                g_score[neighbor] = tentative_g
                f = tentative_g + _heuristic(neighbor, end)
                heapq.heappush(open_set, (f, neighbor))

    return None
