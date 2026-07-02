"""Qt graphics view and scene that render a floor: the grid of cells, named
shop overlays, the active route line with direction arrows, and the
start/stop/destination markers."""

import math
from typing import Optional, List, Tuple, Dict, Any

from PyQt6.QtWidgets import (
    QGraphicsView,
    QGraphicsScene,
    QGraphicsRectItem,
    QGraphicsEllipseItem,
    QGraphicsTextItem,
    QGraphicsPathItem,
)
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QBrush, QPen, QWheelEvent, QPainter, QFont, QPainterPath

# Cell types (must match backend/map_service.py)
WALKABLE, WALL, STAIRS, ELEVATOR, AREA_BLOCKED = 0, 1, 2, 3, 4


def _label_font(cell_size: int, px: int | None = None) -> QFont:
    """Build a bold font sized relative to the cell size, or to an explicit
    pixel size when given."""
    font = QFont("Segoe UI")
    font.setPixelSize(px if px is not None else max(10, cell_size // 3))
    font.setWeight(QFont.Weight.Bold)
    return font

# Mapping of grid cell types to display colors.
CELL_COLORS = {
    WALKABLE: QColor(250, 250, 250),
    WALL: QColor(0, 0, 0),
    AREA_BLOCKED: QColor(100, 116, 139),
    STAIRS: QColor(37, 99, 235),
    ELEVATOR: QColor(109, 40, 217),
}
ROUTE_COLOR = QColor("#0ea5e9")
START_COLOR = QColor(34,197,94)
END_COLOR = QColor(239,68,68)
STOP_COLOR = QColor(249,115,22)


class MapGraphicsView(QGraphicsView):
    """Scrollable/zoomable view that maps screen points to grid (row, col)."""

    def __init__(self, scene: QGraphicsScene, cell_size: int, parent=None):
        super().__init__(scene, parent)
        self.cell_size = cell_size
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Zoom in or out, centered on the cursor position."""
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)

    def scene_pos_to_cell(self, scene_pos: QPointF) -> Tuple[int, int]:
        """Convert a scene coordinate to a (row, col) grid cell."""
        return (int(scene_pos.y() // self.cell_size), int(scene_pos.x() // self.cell_size))


class MapScene(QGraphicsScene):
    """Holds the grid, area overlays, route polyline, and start/stop/end markers."""

    def __init__(self, cell_size: int, parent=None):
        super().__init__(parent)
        self.cell_size = cell_size
        self.path_line_items: List[QGraphicsPathItem] = []
        self.path_halo_items: List[QGraphicsPathItem] = []
        self.path_arrow_items: List[QGraphicsPathItem] = []
        self.start_item = self.end_item = None
        self.stop_items: List[QGraphicsEllipseItem] = []
        self.transition_items: List[Any] = []
        self.area_items: List[Any] = []

    def _remove_items(self, items: List[Any]) -> None:
        """Remove a list of graphics items from the scene, tolerating items
        Qt has already deleted."""
        for it in items:
            try:
                if it.scene() is self:
                    self.removeItem(it)
            except RuntimeError:
                pass
        items.clear()

    def set_grid(
        self,
        grid,
        rows: int,
        cols: int,
        transitions: Optional[Dict[Tuple[int, int], str]] = None,
        areas: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """Redraw the full scene for a newly selected floor: grid cells,
        transition symbols, and named area overlays."""
        self.clear()
        self.start_item, self.end_item = None, None
        self._remove_items(self.path_line_items)
        self._remove_items(self.path_halo_items)
        self._remove_items(self.path_arrow_items)
        self.stop_items.clear()
        self.transition_items.clear()
        self.area_items.clear()
        transitions = transitions or {}

        # Draw each background cell, colored and outlined by its type.
        for r in range(rows):
            for c in range(cols):
                # Supports both a numpy grid and a plain list-of-lists grid.
                t = int(grid[r, c]) if hasattr(grid[r, c], "__int__") else grid[r][c]
                rect = QGraphicsRectItem(
                    c * self.cell_size,
                    r * self.cell_size,
                    self.cell_size - 1,
                    self.cell_size - 1
                )

                if t == WALKABLE:
                    fill = CELL_COLORS[WALKABLE]
                elif t == AREA_BLOCKED:
                    fill = CELL_COLORS[AREA_BLOCKED]
                else:
                    fill = CELL_COLORS.get(t, CELL_COLORS[WALKABLE])

                rect.setBrush(QBrush(fill))

                if (r, c) in transitions:
                    rect.setPen(QPen(QColor(15, 23, 42), 2))
                elif t == WALL:
                    rect.setPen(QPen(QColor(0, 0, 0), 1))
                elif t == AREA_BLOCKED:
                    rect.setPen(QPen(QColor(71, 85, 105), 1))
                else:
                    rect.setPen(QPen(QColor(203, 213, 225), 1))

                rect.setZValue(0)
                self.addItem(rect)

                # Label stairs and elevator cells with an "S" or "E" overlay.
                if t in (STAIRS, ELEVATOR):
                    symbol = "S" if t == STAIRS else "E"
                    txt = QGraphicsTextItem(symbol)
                    txt.setDefaultTextColor(QColor(255, 255, 255))
                    txt.setFont(_label_font(self.cell_size))
                    txt.setZValue(8)
                    br = txt.boundingRect()
                    txt.setPos(
                        c * self.cell_size + self.cell_size / 2 - br.width() / 2,
                        r * self.cell_size + self.cell_size / 2 - br.height() / 2,
                    )
                    self.addItem(txt)
                    self.transition_items.append(txt)

        # Overlay each named area (shop, etc.) as a colored, labeled rectangle.
        for area in (areas or []):
            name = str(area.get("name", "")).strip()
            if not name:
                continue
            if str(area.get("kind", "")).lower() in ("exit", "service"):
                continue
            color_hex = str(area.get("color", "#cbd5e1"))
            fill = QColor(color_hex)
            fill.setAlpha(210)
            border = QColor(color_hex).darker(130)
            pen = QPen(border, 2)
            pen.setCosmetic(True)
            for rect in area.get("rects", []) or []:
                x = int(rect.get("x", 0))
                y = int(rect.get("y", 0))
                w = int(rect.get("w", 0))
                h = int(rect.get("h", 0))
                if w <= 0 or h <= 0:
                    continue
                item = QGraphicsRectItem(
                    x * self.cell_size,
                    y * self.cell_size,
                    w * self.cell_size,
                    h * self.cell_size,
                )
                item.setBrush(QBrush(fill))
                item.setPen(pen)
                item.setZValue(1)
                item.setToolTip(name)
                self.addItem(item)
                self.area_items.append(item)

                # Trim the label so it roughly fits the shop's width.
                max_chars = max(3, int(w * self.cell_size / 8))
                label = name if len(name) <= max_chars else (name[:max_chars - 1] + "…")
                txt = QGraphicsTextItem(label)
                txt.setDefaultTextColor(QColor(17, 24, 39))
                txt.setFont(_label_font(self.cell_size, 11))
                txt.setZValue(2)
                br = txt.boundingRect()
                cx = x * self.cell_size + (w * self.cell_size) / 2 - br.width() / 2
                cy = y * self.cell_size + (h * self.cell_size) / 2 - br.height() / 2
                txt.setPos(cx, cy)
                txt.setToolTip(name)
                self.addItem(txt)
                self.area_items.append(txt)

    def set_path(self, path: List[Tuple[Tuple[int, int], str]]) -> None:
        """Draw the route as a single-color line with a white halo for
        contrast against the grid, plus direction arrows along its length."""
        self.clear_path()
        if len(path) < 2:
            return

        qpath = QPainterPath()
        (row0, col0), _ = path[0]
        qpath.moveTo(col0 * self.cell_size + self.cell_size / 2, row0 * self.cell_size + self.cell_size / 2)
        for i in range(1, len(path)):
            (row, col), _ = path[i]
            qpath.lineTo(col * self.cell_size + self.cell_size / 2, row * self.cell_size + self.cell_size / 2)

        halo = QGraphicsPathItem(qpath)
        halo.setPen(QPen(QColor(255, 255, 255, 230), 10))
        halo.setZValue(4.9)
        self.addItem(halo)
        self.path_halo_items.append(halo)

        item = QGraphicsPathItem(qpath)
        item.setPen(QPen(QColor(ROUTE_COLOR.red(), ROUTE_COLOR.green(), ROUTE_COLOR.blue(), 235), 6))
        item.setZValue(5)
        self.addItem(item)
        self.path_line_items.append(item)
        self._add_arrows(path)

    def _add_arrows(self, path: List[Tuple[Tuple[int, int], str]]) -> None:
        """Place direction-indicating arrow triangles at fixed fractions
        along the route line (35%, 70%, 95% of its length)."""
        pts = [
            QPointF(col * self.cell_size + self.cell_size / 2, row * self.cell_size + self.cell_size / 2)
            for (row, col), _ in path
        ]
        if len(pts) < 2:
            return

        arrow_positions = []
        for frac in (0.35, 0.7, 0.95):
            idx = int(round(frac * (len(pts) - 1)))
            idx = max(1, min(len(pts) - 1, idx))
            if idx not in arrow_positions:
                arrow_positions.append(idx)

        for idx in arrow_positions:
            p0, p1 = pts[idx - 1], pts[idx]
            dx, dy = float(p1.x() - p0.x()), float(p1.y() - p0.y())
            if dx == 0.0 and dy == 0.0:
                continue
            dist = math.hypot(dx, dy)
            ux, uy = dx / dist, dy / dist
            px, py = -uy, ux
            size = max(7.0, self.cell_size * 0.22)
            back, half_w = size * 0.9, size * 0.55
            tip = QPointF(p1.x(), p1.y())
            base = QPointF(p1.x() - ux * back, p1.y() - uy * back)
            left = QPointF(base.x() + px * half_w, base.y() + py * half_w)
            right = QPointF(base.x() - px * half_w, base.y() - py * half_w)
            tri = QPainterPath()
            tri.moveTo(tip)
            tri.lineTo(left)
            tri.lineTo(right)
            tri.closeSubpath()
            a = QGraphicsPathItem(tri)
            a.setBrush(QBrush(QColor(ROUTE_COLOR.red(), ROUTE_COLOR.green(), ROUTE_COLOR.blue(), 240)))
            a.setPen(QPen(QColor(255, 255, 255, 200), 1))
            a.setZValue(5.2)
            self.addItem(a)
            self.path_arrow_items.append(a)

    def clear_path(self) -> None:
        """Remove the route line, halo, and direction arrows from the scene."""
        self._remove_items(self.path_line_items)
        self._remove_items(self.path_halo_items)
        self._remove_items(self.path_arrow_items)

    def _marker(self, row: int, col: int, color: QColor, pen: QPen):
        """Build a circular marker centered in the given cell."""
        m = self.cell_size * 0.15
        s = self.cell_size - 2*m
        item = QGraphicsEllipseItem(col*self.cell_size+m, row*self.cell_size+m, s, s)
        item.setBrush(QBrush(color))
        item.setPen(pen)
        item.setZValue(10)
        self.addItem(item)
        return item

    def clear_point_markers(self) -> None:
        """Remove the start, end, and all stop markers from the scene."""
        if self.start_item:
            self.removeItem(self.start_item)
            self.start_item = None
        if self.end_item:
            self.removeItem(self.end_item)
            self.end_item = None
        self._remove_stop_items()

    def set_start(self, row: int, col: int) -> None:
        """Place the start marker at the given cell, replacing any existing one."""
        if self.start_item:
            self.removeItem(self.start_item)
        self.start_item = self._marker(row, col, START_COLOR, QPen(QColor(255, 255, 255), 3))

    def set_end(self, row: int, col: int) -> None:
        """Place the destination marker at the given cell, replacing any existing one."""
        if self.end_item:
            self.removeItem(self.end_item)
        self.end_item = self._marker(row, col, END_COLOR, QPen(QColor(255, 255, 255), 3))

    def _remove_stop_items(self) -> None:
        """Remove all stop markers and their number labels from the scene."""
        for item in self.stop_items:
            try:
                if item.scene() is self:
                    self.removeItem(item)
            except RuntimeError:
                pass
        self.stop_items.clear()

    def set_stops(self, positions: List[Tuple[int, ...]]) -> None:
        """Draw numbered orange stop markers. Each position is (row, col) or
        (row, col, label), where label overrides the default 1-based number."""
        self._remove_stop_items()
        m = self.cell_size * 0.2
        s = self.cell_size - 2 * self.cell_size * 0.2
        font = _label_font(self.cell_size)
        for i, pos in enumerate(positions):
            row, col = pos[0], pos[1]
            label_num = pos[2] if len(pos) >= 3 else i + 1
            e = QGraphicsEllipseItem(col*self.cell_size+m, row*self.cell_size+m, s, s)
            e.setBrush(QBrush(STOP_COLOR))
            e.setPen(QPen(QColor(194,65,12), 2))
            e.setZValue(10)
            self.addItem(e)
            self.stop_items.append(e)
            t = QGraphicsTextItem(str(label_num))
            t.setDefaultTextColor(QColor(255,255,255))
            t.setFont(font)
            t.setZValue(11)
            br = t.boundingRect()
            # Center label visually inside the stop circle
            t.setPos(col*self.cell_size+m+s/2-br.width()/2, row*self.cell_size+m+s/2-br.height()/2)
            self.addItem(t)
            self.stop_items.append(t)
