# sources used to implement the gui.py :https://doc.qt.io/qt-6/graphicsview.html
"""PyQt6 desktop client: renders the map, handles mouse input for picking a
start, stops, and a destination, and drives step-by-step navigation. All
routing is delegated to the back-end through ApiClient."""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from api_client import ApiClient
from map_widgets import (
    CELL_COLORS,
    END_COLOR,
    MapGraphicsView,
    MapScene,
    ROUTE_COLOR,
    START_COLOR,
    STOP_COLOR,
    WALKABLE,
    WALL,
    STAIRS,
    ELEVATOR,
)

APP_STYLESHEET = """
    * { font-family: "Segoe UI"; font-size: 13px; }
    QMainWindow { background-color: #eef1f5; }
    QWidget#sidePanel { background-color: #ffffff; border-right: 1px solid #dde1e8; }
    QScrollArea { background: transparent; }
    QLabel#panelTitle { font-size: 20px; font-weight: bold; color: #1a1d24; margin-bottom: 6px; }
    QGroupBox {
        font-weight: 600; color: #2d323d; border: 1px solid #e2e6ed;
        border-radius: 8px; margin-top: 12px; padding-top: 14px;
    }
    QGroupBox::title {
        subcontrol-origin: margin; subcontrol-position: top left;
        left: 12px; padding: 0 6px; background-color: #ffffff; color: #2d323d;
    }
    QComboBox {
        min-height: 32px; padding: 4px 10px; border: 1px solid #c8cdd6;
        border-radius: 6px; background: #fff; color: #1a1d24;
    }
    QComboBox:hover { border-color: #59a2f6; }
    QComboBox::drop-down { border: none; padding-right: 8px; }
    QPushButton {
        min-height: 36px; padding: 8px 14px; border: none; border-radius: 6px;
        background-color: #e4e8ee; color: #2d323d; font-weight: 500;
    }
    QPushButton:hover { background-color: #d4dae4; }
    QPushButton:pressed { background-color: #c4cad4; }
    QPushButton#primaryButton { background-color: #3b82f6; color: #ffffff; }
    QPushButton#primaryButton:hover { background-color: #2563eb; }
    QPushButton#primaryButton:pressed { background-color: #1d4ed8; }
    QGraphicsView { background-color: #f8f9fb; border: none; }
    QListWidget {
        border: 1px solid #cfd6e1; border-radius: 6px; background: #ffffff; padding: 4px;
    }
    QListWidget::item { padding: 6px 8px; border-radius: 4px; }
    QListWidget::item:selected { background: #dbeafe; color: #1e3a8a; }
    QCheckBox { color: #2d323d; spacing: 8px; padding: 2px 0; }
"""

LEGEND = [
    ("Walkable corridor", WALKABLE),
    ("Wall", WALL),
    ("Shop / room", "shop"),
    ("Stairs", STAIRS),
    ("Elevator", ELEVATOR),
    ("Route", "path"),
    ("Start", "start"),
    ("Stop", "stop"),
    ("Destination", "end"),
]

Node = Tuple[str, int, int]


class MainWindow(QMainWindow):
    """Main application window: side panel controls plus the map view."""

    def __init__(self, api: ApiClient):
        super().__init__()
        self.api = api
        self.building = api.load_building()
        self.cell_size = 36
        self.current_floor_id = self.building["floors"][0]["id"]
        self._floors: Dict[str, Dict[str, Any]] = {}

        self.start: Optional[Node] = None
        self.stops: List[Node] = []
        self.end: Optional[Node] = None
        self.last_path: Optional[List[Tuple[Tuple[int, int], str]]] = None
        self.nav_runs: List[Dict[str, Any]] = []   # full path split into single-floor runs
        self.nav_active = False
        self.nav_index = 0                          # index of the run currently shown
        self.pending_add_stop = False

        self.setWindowTitle(self.building.get("name", "Indoor Navigation"))
        self.setMinimumSize(980, 640)
        self.resize(1180, 760)
        self.setStyleSheet(APP_STYLESHEET)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        side = QFrame()
        side.setObjectName("sidePanel")
        side.setMinimumWidth(360)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        side_outer = QVBoxLayout(side)
        side_outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        sl = QVBoxLayout(content)
        sl.setContentsMargins(20, 20, 20, 20)

        title = QLabel(self.building.get("name", "Indoor Navigation"))
        title.setObjectName("panelTitle")
        sl.addWidget(title)
        self.selected_label = QLabel("Selected: —")
        self.selected_label.setWordWrap(True)
        sl.addWidget(self.selected_label)

        leg = QGroupBox("Map key")
        leg_l = QVBoxLayout(leg)
        colors = {**CELL_COLORS, "shop": QColor("#a7f3d0"), "path": ROUTE_COLOR, "start": START_COLOR, "stop": STOP_COLOR, "end": END_COLOR}
        for label, key in LEGEND:
            row_w = QWidget()
            row_l = QHBoxLayout(row_w)
            row_l.setContentsMargins(0, 0, 0, 0)
            sw = QFrame()
            sw.setFixedSize(18, 18)
            c = colors.get(key, CELL_COLORS[WALKABLE])
            sw.setStyleSheet(f"background: rgb({c.red()},{c.green()},{c.blue()}); border-radius: 3px;")
            row_l.addWidget(sw)
            row_l.addWidget(QLabel(label))
            row_l.addStretch()
            leg_l.addWidget(row_w)
        sl.addWidget(leg)

        fg = QGroupBox("Floor")
        fl = QVBoxLayout(fg)
        self.floor_combo = QComboBox()
        for f in self.building["floors"]:
            self.floor_combo.addItem(f["name"], f["id"])
        self.floor_combo.currentIndexChanged.connect(self._on_floor_changed)
        fl.addWidget(self.floor_combo)
        sl.addWidget(fg)

        ag = QGroupBox("Accessibility")
        al = QVBoxLayout(ag)
        self.avoid_stairs_cb = QCheckBox("Avoid stairs")
        al.addWidget(self.avoid_stairs_cb)
        sl.addWidget(ag)

        sg = QGroupBox("Stops")
        sgl = QVBoxLayout(sg)
        self.stops_list = QListWidget()
        sgl.addWidget(self.stops_list)
        row = QHBoxLayout()
        add_btn = QPushButton("Add")
        add_btn.clicked.connect(lambda: setattr(self, "pending_add_stop", True))
        rem_btn = QPushButton("Remove")
        rem_btn.clicked.connect(self._remove_stop)
        row.addWidget(add_btn)
        row.addWidget(rem_btn)
        sgl.addLayout(row)
        sl.addWidget(sg)

        self.find_btn = QPushButton("Find route")
        self.find_btn.setObjectName("primaryButton")
        self.find_btn.clicked.connect(self._find_route)
        sl.addWidget(self.find_btn)

        nav_box = QGroupBox("Navigation")
        nav_l = QVBoxLayout(nav_box)
        nav_l.addWidget(QLabel("1. Set start, stops, destination\n2. Find route (stays on your floor)\n3. Use Next floor → to follow each floor"))
        self.nav_status = QLabel("Navigation: —")
        self.nav_status.setWordWrap(True)
        nav_l.addWidget(self.nav_status)
        self.nav_next_btn = QPushButton("Next →")
        self.nav_next_btn.setEnabled(False)
        self.nav_next_btn.clicked.connect(self._on_nav_next)
        nav_l.addWidget(self.nav_next_btn)
        sl.addWidget(nav_box)

        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear)
        sl.addWidget(clear_btn)
        self.eta_label = QLabel("ETA: —")
        sl.addWidget(self.eta_label)
        sl.addStretch()
        layout.addWidget(side)

        self.scene = MapScene(self.cell_size)
        self.view = MapGraphicsView(self.scene, self.cell_size)
        self.view.setBackgroundBrush(QBrush(QColor(248, 249, 251)))
        layout.addWidget(self.view, 1)
        self._draw_floor()

    def _floor_data(self, floor_id: str) -> Dict[str, Any]:
        """Return one floor's data, fetching and caching it from the API on
        first access."""
        if floor_id not in self._floors:
            data = self.api.get_floor(floor_id)
            data["grid_np"] = np.array(data["grid"], dtype=np.int32)
            self._floors[floor_id] = data
        return self._floors[floor_id]

    def _floor_name(self, floor_id: str) -> str:
        """Return the display name for a floor id, or the id itself if unknown."""
        for f in self.building["floors"]:
            if f["id"] == floor_id:
                return f["name"]
        return floor_id

    def _area_at(self, floor_id: str, row: int, col: int) -> Optional[Dict[str, Any]]:
        """Return the named area containing a cell, or None if it is corridor."""
        for area in self._floor_data(floor_id).get("areas", []):
            fp = area.get("footprint")
            if fp:
                x, y, w, h = int(fp["x"]), int(fp["y"]), int(fp["w"]), int(fp["h"])
                if y <= row < y + h and x <= col < x + w:
                    return area
            for r in area.get("rects", []):
                if r["y"] <= row < r["y"] + r["h"] and r["x"] <= col < r["x"] + r["w"]:
                    return area
        return None

    def _clickable(self, floor_id: str, row: int, col: int) -> bool:
        """Return whether a cell may be picked as start, stop, or destination.
        Walls, stairs, and the elevator are excluded; shop interiors are
        allowed and resolved to a nearby walkable cell by the back-end."""
        g = self._floor_data(floor_id)["grid_np"]
        if not (0 <= row < g.shape[0] and 0 <= col < g.shape[1]):
            return False
        return int(g[row, col]) not in (WALL, STAIRS, ELEVATOR)

    def _transitions_on_floor(self, floor_id: str) -> Dict[Tuple[int, int], str]:
        """Map each stairs/elevator cell on a floor to its transition type,
        used to draw the markers on the grid."""
        out: Dict[Tuple[int, int], str] = {}
        for t in self.building.get("transitions", []):
            for n in t.get("nodes", []):
                if n["floor_id"] == floor_id:
                    out[(n["y"], n["x"])] = t["type"]
        return out

    def _switch_floor(self, floor_id: str) -> None:
        """Change the displayed floor and keep the floor dropdown in sync,
        without re-triggering its change signal."""
        if floor_id == self.current_floor_id:
            return
        self.current_floor_id = floor_id
        idx = self.floor_combo.findData(floor_id)
        if idx >= 0:
            self.floor_combo.blockSignals(True)
            self.floor_combo.setCurrentIndex(idx)
            self.floor_combo.blockSignals(False)

    def _build_runs(self, segments: List[List[Node]]) -> None:
        """Flatten a route's segments into single-floor, single-leg runs.

        Each segment is one leg of the route: start to first stop, between
        consecutive stops, or last stop to the destination. A run is the
        portion of one leg that lies on one floor. Splitting on both leg and
        floor means "Next" always advances exactly one stop or one floor
        change at a time, instead of jumping straight to the destination.
        """
        flat: List[Tuple[str, int, int, int]] = []
        for leg, seg in enumerate(segments):
            for fid, r, c in seg:
                flat.append((fid, r, c, leg))
        runs: List[Dict[str, Any]] = []
        for fid, r, c, leg in flat:
            if not runs or runs[-1]["floor"] != fid or runs[-1]["leg"] != leg:
                runs.append({"floor": fid, "leg": leg, "cells": []})
            runs[-1]["cells"].append((r, c))
        self.nav_runs = runs

    def _draw_markers(self) -> None:
        """Draw the start/stop/destination markers for the current floor.

        While navigating, only the end of the current run is marked: the
        final destination on the last run, the next stop if the following
        run is a new leg on the same floor, or a plain marker at the
        stairs/elevator cell if the following run is on a different floor.
        When idle, every start/stop/destination point set by the user is
        shown on the floor it belongs to.
        """
        self.scene.clear_point_markers()
        if self.nav_active and self.nav_runs and self.nav_index < len(self.nav_runs):
            run = self.nav_runs[self.nav_index]
            r, c = run["cells"][-1]
            if self.nav_index == len(self.nav_runs) - 1:
                self.scene.set_end(r, c)
            else:
                nxt = self.nav_runs[self.nav_index + 1]
                if nxt["leg"] != run["leg"]:
                    self.scene.set_stops([(r, c, run["leg"] + 1)])
                else:
                    self.scene.set_stops([(r, c, "")])
            return
        if self.start and self.start[0] == self.current_floor_id:
            self.scene.set_start(self.start[1], self.start[2])
        if self.end and self.end[0] == self.current_floor_id:
            self.scene.set_end(self.end[1], self.end[2])
        self.scene.set_stops(
            [(r, c, i + 1) for i, (fid, r, c) in enumerate(self.stops) if fid == self.current_floor_id]
        )

    def _draw_floor(self) -> None:
        """Redraw the grid, route line, and markers for the current floor."""
        data = self._floor_data(self.current_floor_id)
        grid = data["grid_np"]
        rows, cols = grid.shape
        self.scene.set_grid(
            grid, rows, cols,
            transitions=self._transitions_on_floor(self.current_floor_id),
            areas=data.get("areas", []),
        )
        self.scene.setSceneRect(0, 0, cols * self.cell_size, rows * self.cell_size)
        if self.last_path:
            self.scene.set_path([p for p in self.last_path if p[1] == self.current_floor_id])
        self._draw_markers()

    def _on_floor_changed(self, index: int) -> None:
        fid = self.floor_combo.itemData(index)
        if fid and fid != self.current_floor_id:
            self.current_floor_id = fid
            self._draw_floor()

    def _point_dict(self, node: Node) -> Dict[str, Any]:
        """Convert an internal (floor, row, col) node to the API's point format."""
        return {"floor_id": node[0], "row": node[1], "col": node[2]}

    def _find_route(self) -> None:
        """Request a route from the back-end and start navigation from the
        first run, without changing the currently displayed floor."""
        if not self.start or not self.end:
            QMessageBox.warning(self, "Route", "Set start (left-click) and destination (right-click).")
            return
        try:
            result = self.api.find_route(
                self._point_dict(self.start),
                self._point_dict(self.end),
                [self._point_dict(s) for s in self.stops],
                self.avoid_stairs_cb.isChecked(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "Route", str(exc))
            return
        segments = [[(p["floor_id"], p["row"], p["col"]) for p in seg] for seg in result["segments"]]
        self._build_runs(segments)
        eta = result.get("eta_seconds", 0)
        self.eta_label.setText(f"ETA: {int(round(eta))} sec")
        self.nav_active = True
        self.nav_index = 0
        self._show_run()

    def _show_run(self) -> None:
        """Display the current navigation run as a single route line on its floor."""
        if not self.nav_runs or self.nav_index >= len(self.nav_runs):
            self.last_path = None
            self._draw_floor()
            self._update_nav_ui()
            return
        run = self.nav_runs[self.nav_index]
        self.last_path = [((r, c), run["floor"]) for (r, c) in run["cells"]]
        self._switch_floor(run["floor"])
        self._draw_floor()
        self._update_nav_ui()

    def _update_nav_ui(self) -> None:
        """Update the navigation status text and the Next button's label
        and enabled state to match the current run."""
        if not self.nav_active or not self.nav_runs:
            self.nav_status.setText("Navigation: —")
            self.nav_next_btn.setEnabled(False)
            self.nav_next_btn.setText("Next →")
            return
        n = len(self.nav_runs)
        if self.nav_index >= n:
            self.nav_status.setText("Navigation: you have arrived")
            self.nav_next_btn.setEnabled(False)
            self.nav_next_btn.setText("Done")
            return
        run = self.nav_runs[self.nav_index]
        floor = self._floor_name(run["floor"])
        if self.nav_index == n - 1:
            self.nav_status.setText(f"Step {self.nav_index + 1}/{n} — {floor}: walk to your destination.")
            self.nav_next_btn.setText("Finish →")
        else:
            nxt = self.nav_runs[self.nav_index + 1]
            if nxt["floor"] != run["floor"]:
                nxt_floor = self._floor_name(nxt["floor"])
                self.nav_status.setText(
                    f"Step {self.nav_index + 1}/{n} — {floor}: reach the marked point, then take the stairs/lift to {nxt_floor}."
                )
                self.nav_next_btn.setText("Next floor →")
            else:
                self.nav_status.setText(
                    f"Step {self.nav_index + 1}/{n} — {floor}: reach stop {run['leg'] + 1}, then continue."
                )
                self.nav_next_btn.setText("Next stop →")
        self.nav_next_btn.setEnabled(True)

    def _on_nav_next(self) -> None:
        """Advance to the next run, or mark navigation complete on the last one."""
        if not self.nav_active or not self.nav_runs:
            return
        if self.nav_index >= len(self.nav_runs) - 1:
            self.nav_index = len(self.nav_runs)
            self.last_path = None
            self._draw_floor()
            self._update_nav_ui()
            return
        self.nav_index += 1
        self._show_run()

    def _remove_stop(self) -> None:
        """Remove the selected stop from the list and discard any computed route."""
        row = self.stops_list.currentRow()
        if row >= 0:
            del self.stops[row]
            self._refresh_stops()
            self._reset_route()
            self._draw_floor()

    def _refresh_stops(self) -> None:
        """Rebuild the stops list widget from the current stop points."""
        self.stops_list.clear()
        for i, (fid, r, c) in enumerate(self.stops):
            self.stops_list.addItem(f"{i + 1}. {self._floor_name(fid)} ({r}, {c})")

    def _clear(self) -> None:
        """Reset start, stops, destination, and any active navigation."""
        self.start = self.end = None
        self.stops.clear()
        self.last_path = None
        self.nav_runs = []
        self.nav_active = False
        self.nav_index = 0
        self.pending_add_stop = False
        self.eta_label.setText("ETA: —")
        self._refresh_stops()
        self._update_nav_ui()
        self._draw_floor()

    def _reset_route(self) -> None:
        """Discard the current route and navigation state without touching
        the chosen start, stops, or destination."""
        self.last_path = None
        self.nav_runs = []
        self.nav_active = False
        self.nav_index = 0
        self._update_nav_ui()

    def mousePressEvent(self, event) -> None:
        """Handle map clicks: left-click sets the start point or adds a stop
        when adding is pending, right-click sets the destination."""
        p = self.view.mapFromGlobal(event.globalPosition().toPoint())
        if not self.view.rect().contains(p):
            return super().mousePressEvent(event)
        row, col = self.view.scene_pos_to_cell(self.view.mapToScene(p))
        if not self._clickable(self.current_floor_id, row, col):
            return super().mousePressEvent(event)

        area = self._area_at(self.current_floor_id, row, col)
        self.selected_label.setText(
            f"Selected: {area['name']}" if area else f"Selected: corridor ({row}, {col})"
        )
        node = (self.current_floor_id, row, col)
        if event.button() == Qt.MouseButton.LeftButton:
            if self.pending_add_stop:
                self.stops.append(node)
                self.pending_add_stop = False
                self._refresh_stops()
            else:
                self.start = node
            self._reset_route()
        elif event.button() == Qt.MouseButton.RightButton:
            self.end = node
            self._reset_route()
        self._draw_floor()
        super().mousePressEvent(event)


def run_gui(api: ApiClient) -> None:
    """Create the Qt application and main window, and run the event loop."""
    app = QApplication([])
    w = MainWindow(api)
    w.show()
    app.exec()
