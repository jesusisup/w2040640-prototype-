"""Defines the mall building: floor dimensions, shop placement, corridor
layout, and the obstacle pattern used to make routing non-trivial.

Each floor is a 2D grid. Cell values: 0 = walkable, 1 = wall, 2 = stairs,
3 = elevator. Floors share the same corridor skeleton (a ring around the
perimeter, a central spine, and two shop corridors) but differ in shop
sizes, names, and wall obstacles, defined per floor in FLOOR_SHOPS and
WALL_SEGMENTS below.
"""

from collections import deque

W, G, S, E = 1, 0, 2, 3                  # wall, walkable, stairs, elevator
WIDTH, HEIGHT = 30, 20
LAYOUT_VERSION = 13                      # increment to force a database reseed
STAIRS = (15, 4)                         # (col, row) on the central spine
ELEVATOR = (15, 13)
ENTRANCE_ROW = HEIGHT - 2
ENTRANCE_COLS = (13, 14, 15, 16)

# Row bands shared by every floor: north shops occupy rows N_TOP..N_WALL with
# their corridor at N_CORRIDOR; south shops occupy S_WALL..S_BOT with their
# corridor at S_CORRIDOR.
N_TOP, N_WALL, N_CORRIDOR = 2, 6, 7
S_CORRIDOR, S_WALL, S_BOT = 12, 13, 17

# Shop layout per floor variant: (side, start column, width, name, kind).
FLOOR_SHOPS = {
    0: [
        ("N", 3, 3, "Kiosk", "store"), ("N", 6, 4, "Fashion", "store"), ("N", 10, 3, "Books", "store"),
        ("N", 17, 5, "Tech", "store"), ("N", 22, 5, "Shoes", "store"),
        ("S", 3, 5, "Market", "store"), ("S", 8, 5, "Bakery", "food"),
        ("S", 17, 5, "Chemist", "facility"), ("S", 22, 5, "Cafe", "food"),
    ],
    1: [
        ("N", 3, 3, "Pool", "entertainment"), ("N", 6, 4, "Cinema", "entertainment"), ("N", 10, 3, "VR", "entertainment"),
        ("N", 17, 5, "Arcade", "entertainment"), ("N", 22, 5, "Bowling", "entertainment"),
        ("S", 3, 5, "Karaoke", "entertainment"), ("S", 8, 5, "Kids", "entertainment"),
        ("S", 17, 5, "Golf", "entertainment"), ("S", 22, 5, "Toys", "store"),
    ],
    2: [
        ("N", 3, 3, "HR", "facility"), ("N", 6, 4, "Finance", "facility"), ("N", 10, 3, "Legal", "facility"),
        ("N", 17, 5, "Suite A", "facility"), ("N", 22, 5, "Suite B", "facility"),
        ("S", 3, 5, "Meeting", "facility"), ("S", 8, 5, "Print", "facility"),
        ("S", 17, 5, "Co-work", "facility"), ("S", 22, 5, "Mail", "facility"),
    ],
    3: [
        ("N", 3, 3, "Bar", "food"), ("N", 6, 4, "Lounge", "food"), ("N", 10, 3, "Tea", "food"),
        ("N", 17, 5, "Sushi", "food"), ("N", 22, 5, "Grill", "food"),
        ("S", 3, 5, "Gym", "facility"), ("S", 8, 5, "Spa", "facility"),
        ("S", 17, 5, "Buffet", "food"), ("S", 22, 5, "Gelato", "food"),
    ],
}

# Extra wall cells per floor that break up the open spine and ring corridors
# into dead ends and chicanes, so the shortest path is not a straight line.
# The stairs and elevator access cells are never included here, so every
# floor stays fully connected.
WALL_SEGMENTS = {
    0: [(2, 13), (2, 14), (3, 16), (3, 15), (5, 13), (5, 14),       # north spine maze
        (14, 13), (14, 14), (16, 16), (16, 15), (17, 13), (17, 14),  # south spine maze
        (9, 1), (11, 28)],                                          # ring chicanes
    1: [(2, 16), (2, 15), (3, 13), (3, 14), (5, 13), (5, 14),
        (14, 16), (14, 15), (16, 13), (16, 14), (17, 16), (17, 15),
        (10, 1), (8, 28)],
    2: [(2, 13), (2, 14), (3, 16), (3, 15), (5, 13), (5, 14),
        (15, 13), (15, 14), (17, 16), (17, 15), (14, 16), (14, 15),
        (8, 1), (10, 28)],
    3: [(2, 16), (2, 15), (3, 13), (3, 14), (5, 13), (5, 14),
        (15, 16), (15, 15), (14, 13), (14, 14), (17, 13), (17, 14),
        (11, 1), (9, 28)],
}

PALETTE = ["#6ee7b7", "#f9a8d4", "#93c5fd", "#fdba74", "#86efac", "#fde047",
           "#c4b5fd", "#fca5a5", "#a7f3d0", "#fbcfe8", "#bae6fd", "#ddd6fe"]

FLOOR_META = [
    ("floor_1", "Ground Floor", 0),
    ("floor_2", "Level 2", 1),
    ("floor_3", "Level 3", 2),
    ("floor_4", "Level 4", 3),
]


def _blank() -> list:
    return [[W] * WIDTH for _ in range(HEIGHT)]


def _carve(g: list, x: int, y: int, w: int, h: int) -> None:
    """Mark a width x height rectangle of the grid as walkable."""
    for r in range(y, min(y + h, HEIGHT)):
        for c in range(x, min(x + w, WIDTH)):
            g[r][c] = G


def _shop(g: list, side: str, x: int, w: int) -> None:
    """Carve a walled shop with a single door on its corridor-facing wall."""
    door = x + w // 2
    if side == "N":
        top, bot, wall, corridor = N_TOP, N_WALL, N_WALL, N_CORRIDOR
        interior = range(N_TOP + 1, N_WALL)
    else:
        top, bot, wall, corridor = S_WALL, S_BOT, S_WALL, S_CORRIDOR
        interior = range(S_WALL + 1, S_BOT)
    for r in range(top, bot + 1):
        for c in range(x, x + w):
            g[r][c] = W
    for r in interior:
        for c in range(x + 1, x + w - 1):
            g[r][c] = G
    g[wall][door] = g[corridor][door] = G


def _atrium(g: list) -> None:
    """Carve a walled central hall with doorways into the spine, the shop
    wings, and the outer ring corridors."""
    x, y, w, h = 9, 8, 12, 4
    _carve(g, x, y, w, h)
    top, bot, left, right = y, y + h - 1, x, x + w - 1
    for c in range(left, right + 1):
        g[top][c] = g[bot][c] = W
    for r in range(top, bot + 1):
        g[r][left] = g[r][right] = W
    for c in (11, 12, 17, 18):
        g[top][c] = g[bot][c] = G
    g[top][14] = g[top][15] = g[bot][14] = g[bot][15] = G
    for r in (9, 10):
        g[r][left] = g[r][right] = G


def _seal(g: list) -> None:
    """Flood-fill from the building entrance, stairs, and elevator, then wall
    off any walkable cell that the fill did not reach. Guarantees every
    remaining walkable cell is part of one connected floor."""
    seeds = [(ENTRANCE_ROW, c) for c in ENTRANCE_COLS]
    seeds += [(STAIRS[1], STAIRS[0]), (ELEVATOR[1], ELEVATOR[0])]
    seen: set[tuple[int, int]] = set()
    q: deque[tuple[int, int]] = deque()
    for cell in seeds:
        if g[cell[0]][cell[1]] != W:
            seen.add(cell)
            q.append(cell)
    while q:
        r, c = q.popleft()
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if 0 <= nr < HEIGHT and 0 <= nc < WIDTH and g[nr][nc] != W and (nr, nc) not in seen:
                seen.add((nr, nc))
                q.append((nr, nc))
    for r in range(HEIGHT):
        for c in range(WIDTH):
            if g[r][c] != W and (r, c) not in seen:
                g[r][c] = W


def make_mall_grid(variant: int = 0) -> list:
    """Build the grid for one floor variant: corridors, shops, stairs,
    elevator, entrance, and obstacle wall segments."""
    g = _blank()
    _carve(g, 1, 1, 28, 2)              # top ring corridor
    _carve(g, 1, 17, 28, 2)             # bottom ring corridor
    _carve(g, 1, 1, 2, 18)              # left ring corridor
    _carve(g, 27, 1, 2, 18)             # right ring corridor
    _carve(g, 13, 1, 4, 18)             # central spine
    _carve(g, 1, N_CORRIDOR, 28, 1)     # corridor serving the north shops
    _carve(g, 1, S_CORRIDOR, 28, 1)     # corridor serving the south shops
    _atrium(g)
    for side, x, w, *_ in FLOOR_SHOPS[variant]:
        _shop(g, side, x, w)
    g[STAIRS[1]][STAIRS[0]] = S
    g[ELEVATOR[1]][ELEVATOR[0]] = E
    for c in ENTRANCE_COLS:
        g[ENTRANCE_ROW][c] = G
    for r, c in WALL_SEGMENTS.get(variant, []):
        g[r][c] = W
    _seal(g)
    return g


def _area(side: str, x: int, w: int, name: str, kind: str, color: str) -> dict:
    """Build the area metadata for one shop: the interior rectangle used for
    drawing and labeling, the full footprint including walls, and the door
    location used for click detection and routing."""
    door = x + w // 2
    if side == "N":
        iy, ih, fp_y = N_TOP + 1, N_WALL - N_TOP - 1, N_TOP
        drow = N_WALL
    else:
        iy, ih, fp_y = S_WALL + 1, S_BOT - S_WALL - 1, S_WALL
        drow = S_WALL
    return {
        "name": name, "kind": kind, "color": color,
        "rects": [{"x": x + 1, "y": iy, "w": w - 2, "h": ih}],
        "footprint": {"x": x, "y": fp_y, "w": w, "h": 5},
        "door": {"row": drow, "col": door},
    }


def floor_areas(variant: int) -> list:
    """Return all named areas for one floor variant: every shop plus the
    atrium and entrance, used for map labels, colors, and click detection."""
    areas = [_area(side, x, w, name, kind, PALETTE[i % len(PALETTE)])
             for i, (side, x, w, name, kind) in enumerate(FLOOR_SHOPS[variant])]
    areas.append({"name": "Atrium", "kind": "exit", "color": "#e2e8f0",
                  "rects": [{"x": 10, "y": 9, "w": 10, "h": 2}]})
    areas.append({"name": "Entrance", "kind": "exit", "color": "#4ade80",
                  "rects": [{"x": 13, "y": 18, "w": 4, "h": 1}],
                  "door": {"row": ENTRANCE_ROW, "col": 14}})
    return areas


def build_building_data(name: str = "Riverside Mall", route_config: dict | None = None) -> dict:
    """Build the full building document: all floors, their areas, and the
    stairs/elevator transitions connecting them. This is the single source
    of map data loaded into the database on seed and reseed."""
    cfg = dict(route_config or {"meters_per_cell": 1.0, "walking_speed_mps": 1.2})
    cfg["layout_version"] = LAYOUT_VERSION
    floors = [
        {"id": fid, "name": fname, "width": WIDTH, "height": HEIGHT,
         "grid": make_mall_grid(var), "areas": floor_areas(var)}
        for fid, fname, var in FLOOR_META
    ]
    sx, sy, ex, ey = STAIRS[0], STAIRS[1], ELEVATOR[0], ELEVATOR[1]
    ids = [f[0] for f in FLOOR_META]
    return {
        "building_name": name,
        "route_config": cfg,
        "floors": floors,
        "transitions": [
            {"id": "stairs", "type": "stairs", "nodes": [{"floor_id": f, "x": sx, "y": sy} for f in ids]},
            {"id": "elevator", "type": "elevator", "nodes": [{"floor_id": f, "x": ex, "y": ey} for f in ids]},
        ],
    }
