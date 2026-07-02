"""Loads the mall layout from backend.mall_layout into SQLite, and replaces
the stored data whenever LAYOUT_VERSION changes so layout edits always
take effect on the next backend start."""

import json

from backend.database import building_count, get_connection, init_db, insert_building, insert_floor, insert_transition
from backend.mall_layout import LAYOUT_VERSION, build_building_data


def _stored_layout_version() -> int:
    """Return the layout_version recorded in the database, or 0 if no
    building has been stored yet."""
    with get_connection() as conn:
        row = conn.execute("SELECT route_config FROM buildings ORDER BY id LIMIT 1").fetchone()
    if row is None:
        return 0
    return int(json.loads(row["route_config"]).get("layout_version", 0))


def _import_data(data: dict) -> None:
    """Clear any existing building data and insert the given building document."""
    if building_count() > 0:
        with get_connection() as conn:
            conn.execute("DELETE FROM transitions")
            conn.execute("DELETE FROM floors")
            conn.execute("DELETE FROM buildings")
            conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('buildings', 'floors', 'transitions')")
            conn.commit()
    bid = insert_building(data["building_name"], data.get("route_config", {}))
    for i, floor in enumerate(data["floors"]):
        insert_floor(
            bid, floor["id"], floor["name"], floor["width"], floor["height"],
            floor["grid"], floor.get("areas", []), i,
        )
    for t in data.get("transitions", []):
        insert_transition(bid, t["id"], t["type"], t["nodes"])


def seed_if_empty() -> None:
    """Create the schema if needed, then populate it on first run or replace
    all stored map data when the code's LAYOUT_VERSION no longer matches
    what is in the database."""
    init_db()
    data = build_building_data()
    if building_count() == 0 or _stored_layout_version() != LAYOUT_VERSION:
        _import_data(data)
