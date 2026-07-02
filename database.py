"""SQLite schema, connection helper, and CRUD functions for buildings,
floors, and stairs/elevator transitions."""
# sources used to implement the database.py :https://www.sqlite.org/docs.html
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

_DEFAULT_DB = Path(__file__).resolve().parent / "navigation.db"
DB_PATH = Path(os.environ.get("NAVIGATION_DB_PATH", _DEFAULT_DB))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS buildings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    route_config TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS floors (
    building_id INTEGER NOT NULL,
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    grid_json TEXT NOT NULL,
    areas_json TEXT NOT NULL DEFAULT '[]',
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (building_id, id),
    FOREIGN KEY (building_id) REFERENCES buildings(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transitions (
    building_id INTEGER NOT NULL,
    id TEXT NOT NULL,
    type TEXT NOT NULL,
    nodes_json TEXT NOT NULL,
    PRIMARY KEY (building_id, id),
    FOREIGN KEY (building_id) REFERENCES buildings(id) ON DELETE CASCADE
);
"""


def get_connection() -> sqlite3.Connection:
    """Open a new connection with row access by column name and foreign
    key enforcement enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create the database schema if it does not already exist."""
    with get_connection() as conn:
        conn.executescript(_SCHEMA)
        conn.commit()


def building_count() -> int:
    """Return the number of buildings currently stored."""
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM buildings").fetchone()
        return int(row["n"])


def insert_building(name: str, route_config: Dict[str, Any]) -> int:
    """Insert a building and return its generated id."""
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO buildings (name, route_config) VALUES (?, ?)",
            (name, json.dumps(route_config)),
        )
        conn.commit()
        return int(cur.lastrowid)


def insert_floor(
    building_id: int,
    floor_id: str,
    name: str,
    width: int,
    height: int,
    grid: List[List[int]],
    areas: List[Dict[str, Any]],
    sort_order: int,
) -> None:
    """Insert one floor's grid and area metadata for a building."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO floors (building_id, id, name, width, height, grid_json, areas_json, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                building_id,
                floor_id,
                name,
                width,
                height,
                json.dumps(grid),
                json.dumps(areas),
                sort_order,
            ),
        )
        conn.commit()


def insert_transition(
    building_id: int,
    transition_id: str,
    transition_type: str,
    nodes: List[Dict[str, Any]],
) -> None:
    """Insert one stairs/elevator transition linking nodes across floors."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO transitions (building_id, id, type, nodes_json)
            VALUES (?, ?, ?, ?)
            """,
            (building_id, transition_id, transition_type, json.dumps(nodes)),
        )
        conn.commit()


def list_buildings() -> List[Dict[str, Any]]:
    """Return every building's id, name, and route configuration."""
    with get_connection() as conn:
        rows = conn.execute("SELECT id, name, route_config FROM buildings ORDER BY id").fetchall()
    return [
        {"id": row["id"], "name": row["name"], "route_config": json.loads(row["route_config"])}
        for row in rows
    ]


def get_building(building_id: int) -> Optional[Dict[str, Any]]:
    """Return a building's metadata, floor list, and transitions, or None
    if the building does not exist."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, name, route_config FROM buildings WHERE id = ?",
            (building_id,),
        ).fetchone()
        if row is None:
            return None
        floors = conn.execute(
            """
            SELECT id, name, width, height, sort_order
            FROM floors WHERE building_id = ?
            ORDER BY sort_order, id
            """,
            (building_id,),
        ).fetchall()
        transitions = conn.execute(
            "SELECT id, type, nodes_json FROM transitions WHERE building_id = ?",
            (building_id,),
        ).fetchall()
    return {
        "id": row["id"],
        "name": row["name"],
        "route_config": json.loads(row["route_config"]),
        "floors": [
            {
                "id": f["id"],
                "name": f["name"],
                "width": f["width"],
                "height": f["height"],
            }
            for f in floors
        ],
        "transitions": [
            {
                "id": t["id"],
                "type": t["type"],
                "nodes": json.loads(t["nodes_json"]),
            }
            for t in transitions
        ],
    }


def get_floor(building_id: int, floor_id: str) -> Optional[Dict[str, Any]]:
    """Return one floor's grid and area metadata, or None if not found."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, name, width, height, grid_json, areas_json
            FROM floors WHERE building_id = ? AND id = ?
            """,
            (building_id, floor_id),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "width": row["width"],
        "height": row["height"],
        "grid": json.loads(row["grid_json"]),
        "areas": json.loads(row["areas_json"]),
    }


def load_building_map_data(building_id: int) -> Optional[Dict[str, Any]]:
    """Load full map document (floors + transitions) for routing."""
    building = get_building(building_id)
    if building is None:
        return None
    floors: List[Dict[str, Any]] = []
    for meta in building["floors"]:
        floor = get_floor(building_id, meta["id"])
        if floor is None:
            continue
        floors.append(
            {
                "id": floor["id"],
                "name": floor["name"],
                "width": floor["width"],
                "height": floor["height"],
                "grid": floor["grid"],
                "areas": floor["areas"],
            }
        )
    return {
        "building_name": building["name"],
        "route_config": building["route_config"],
        "floors": floors,
        "transitions": building["transitions"],
    }
