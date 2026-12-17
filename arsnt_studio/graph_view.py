"""The workflow graph page (#29): the dependency graph of the board, an accessible list of the same tasks, and the
selected task's prerequisites, blockers and links. Selection and viewport survive a refresh of the same study; a
stale board keeps its picture with the links off."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsPathItem, QGraphicsPolygonItem, QGraphicsRectItem, QGraphicsScene,
    QGraphicsSimpleTextItem, QGraphicsView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QSplitter, QStyle, QVBoxLayout, QWidget,
)

from . import graph as gm
from . import remaster_view as rv
from .theme import status_colors

NODE_W, NODE_H, GAP_X, GAP_Y = 124, 46, 44, 30
LANE = 5        # edges through the same gap each get their own lane, so none share a stretch of line


class NodeItem(QGraphicsRectItem):
    def __init__(self, node: gm.Node, theme: str):
        super().__init__(0, 0, NODE_W, NODE_H)
        self.name = node.name
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self.setToolTip(node.summary)
        colors = status_colors(gm.STATES[node.state][2], theme)
        bg, fg = colors if colors else (QColor('#F1F5F9'), QColor('#334155'))
        self.setBrush(QBrush(bg))
        pen = QPen(fg, 1.4)
        if node.in_cycle or node.state == 'missing':
            pen.setStyle(Qt.DashLine)
            pen.setWidthF(2)
        self.setPen(pen)
        self._pen = pen
        mark = f"  {gm.STATES['review'][0]}" if node.review_waiting else ''
        font = QFont()
        font.setBold(True)
        title = QGraphicsSimpleTextItem(self._fit(f'{node.icon}  {node.name}{mark}', font), self)
        title.setFont(font)
        title.setBrush(QBrush(fg))
        title.setPos(8, 6)
        short = f'unknown: {node.status}' if node.state == 'unknown' else gm.STATES[node.state][1]
        state = QGraphicsSimpleTextItem(self._fit(short + (' · cycle' if node.in_cycle else ''), QFont()), self)
        state.setBrush(QBrush(fg))
        state.setPos(8, 25)

    @staticmethod
    def _fit(text: str, font: QFont) -> str:
        """The text, shortened with … to the box; the full wording is in the tooltip and the lists."""
        return QFontMetrics(font).elidedText(text, Qt.ElideRight, NODE_W - 14)

    def paint(self, painter, option, widget=None):
        option.state &= ~QStyle.State_Selected      # Qt's selection outline is dashed, like a cycle: ours is solid
        super().paint(painter, option, widget)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedHasChanged:
            pen = QPen(self._pen)
            if value:
                pen.setWidthF(3.2)
                pen.setStyle(Qt.SolidLine)
            self.setPen(pen)
        return super().itemChange(change, value)


class GraphView(QGraphicsView):
    """Keyboard: arrows move between tasks (left and right follow the dependencies' columns), + and - zoom, 0
    fits, Enter opens the task in the workflow table."""
    moved = Signal(str)
    activated = Signal(str)

    def __init__(self):
        super().__init__()
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setFocusPolicy(Qt.StrongFocus)
        self.graph: gm.Graph | None = None
        self.current: str | None = None
        self.setAccessibleName('Workflow dependency graph')

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(event)

    def zoom(self, factor: float):
        self.scale(factor, factor)

    def fit(self):
        if self.scene() and not self.scene().itemsBoundingRect().isEmpty():
            self.fitInView(self.scene().itemsBoundingRect().adjusted(-20, -20, 20, 20), Qt.KeepAspectRatio)
            if self.transform().m11() > 1:      # a small graph stays at its natural size
                self.resetTransform()
                self.centerOn(self.scene().itemsBoundingRect().center())

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(1.15)
        elif key == Qt.Key_Minus:
            self.zoom(1 / 1.15)
        elif key == Qt.Key_0:
            self.fit()
        elif key in (Qt.Key_Return, Qt.Key_Enter) and self.current:
            node = self.graph.nodes.get(self.current) if self.graph else None
            if node is not None and node.state != 'missing':      # a missing task has no row to open
                self.activated.emit(self.current)
        elif key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and self.graph and self.graph.nodes:
            target = self._step(key)
            if target:
                self.moved.emit(target)
        else:
            super().keyPressEvent(event)

    def _step(self, key) -> str | None:
        g = self.graph
        node = g.nodes.get(self.current) if self.current else None
        if node is None:
            first = g.column(0)
            return first[0].name if first else None
        if key in (Qt.Key_Up, Qt.Key_Down):
            other = g.at(node.column, node.row + (-1 if key == Qt.Key_Up else 1))
            return other.name if other else None
        step = -1 if key == Qt.Key_Left else 1
        column = node.column + step
        while 0 <= column < g.columns:
            nodes = g.column(column)
            if nodes:
                return min(nodes, key=lambda n: abs(n.row - node.row)).name
            column += step
        return None


class WorkflowGraphPage(QWidget):
    """open_target(target): the main window's link handler, for the details' links."""
    def __init__(self, open_target, theme_name):
        super().__init__()
        self._open_target = open_target
        self._theme = theme_name
        self.snapshot = None
        self.graph: gm.Graph | None = None
        self.study_id = None
        self.remaster = None            # Core's record of the Remaster drawn, instead of a board (#75)
        self.stale = False
        self._items: dict[str, NodeItem] = {}
        self.edge_paths: dict = {}
        self.edge_lanes: dict = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        bar = QHBoxLayout()
        for text, slot in (('Zoom in', lambda: self.view.zoom(1.15)), ('Zoom out', lambda: self.view.zoom(1 / 1.15)),
                           ('Fit', lambda: self.view.fit())):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        legend = '   '.join(f'{icon} {label}' for key, (icon, label, _w) in gm.STATES.items() if key != 'unknown')
        self.legend = QLabel(legend + '   · dashed: in a cycle or not recorded')
        self.legend.setObjectName('sectionHint')
        self.legend.setWordWrap(True)
        bar.addWidget(self.legend, 1)
        lay.addLayout(bar)
        self.status = QLabel('')
        self.status.setObjectName('sectionHint')
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        split = QSplitter(Qt.Horizontal)
        self.scene = QGraphicsScene(self)
        self.scene.selectionChanged.connect(self._scene_selected)
        self.view = GraphView()
        self.view.setScene(self.scene)
        self.view.moved.connect(self.select)
        self.view.activated.connect(lambda name: self._open(('task', name)))
        split.addWidget(self.view)
        side = QWidget()
        side_lay = QVBoxLayout(side)
        side_lay.setContentsMargins(0, 0, 0, 0)
        side_lay.addWidget(QLabel('Tasks (keyboard and screen readers)'))
        self.node_list = QListWidget()
        self.node_list.setAccessibleName('Workflow tasks, with their state and prerequisites')
        self.node_list.currentItemChanged.connect(self._list_selected)
        side_lay.addWidget(self.node_list, 1)
        side_lay.addWidget(QLabel('Selected task'))
        self.details = QListWidget()
        self.details.setAccessibleName('Selected task: prerequisites, blockers and links')
        self.details.itemClicked.connect(lambda item: self._open(item.data(Qt.UserRole)))
        self.details.itemActivated.connect(lambda item: self._open(item.data(Qt.UserRole)))     # Enter
        side_lay.addWidget(self.details, 2)
        split.addWidget(side)
        split.setSizes([700, 380])
        lay.addWidget(split, 1)
        self.show_message('No board yet.')

    # ------------------------------------------------------------ board
    def show_message(self, text: str):
        self.snapshot, self.graph, self.study_id, self.remaster = None, None, None, None
        self.scene.clear()
        self._items = {}
        self.node_list.clear()
        self.details.clear()
        self.view.graph, self.view.current = None, None
        self.status.setText(text)

    def set_board(self, snapshot):
        """Draw the board. The same study keeps its selection and viewport; another study starts afresh."""
        same = self.study_id == snapshot['study']['id']
        keep = self.selected() if same else None
        transform, center = (self.view.transform(), self.view.mapToScene(self.view.viewport().rect().center())) \
            if same and self._items else (None, None)
        self.snapshot, self.study_id, self.stale, self.remaster = snapshot, snapshot['study']['id'], False, None
        self.graph = gm.build(snapshot)
        self._draw()
        notes = []
        if self.graph.cycle:
            notes.append('Dependency cycle: ' + ', '.join(self.graph.cycle) + ' (none of them can become ready).')
        if self.graph.missing:
            notes.append('Not recorded but depended on: ' + ', '.join(self.graph.missing) + '.')
        self.status.setText(' '.join(notes) or f"{snapshot['study']['name']}: {len(snapshot['tasks'])} tasks, "
                                               f'dependencies as Core recorded them.')
        self.details.setEnabled(True)
        if transform is not None:
            self.view.setTransform(transform)
            self.view.centerOn(center)
        else:
            self.view.fit()
        self.select(keep if keep in (self.graph.nodes if self.graph else {}) else None, reveal=transform is None)

    def set_remaster(self, record: dict, key: str):
        """Draw a Remaster's stages with the dependencies Core recorded (#75). The same Remaster keeps its selection
        and viewport; another starts afresh."""
        same = self.study_id == key and self.remaster is not None
        keep = self.selected() if same else None
        transform, center = (self.view.transform(), self.view.mapToScene(self.view.viewport().rect().center())) \
            if same and self._items else (None, None)
        self.snapshot, self.study_id, self.stale, self.remaster = None, key, False, record
        self.graph = rv.graph(record)
        self._draw()
        self.status.setText(f"Remaster {record['name']}: {len(record['stages'])} stages, dependencies as Core "
                            f"recorded them. The report is written whatever the other stages did.")
        self.details.setEnabled(True)
        if transform is not None:
            self.view.setTransform(transform)
            self.view.centerOn(center)
        else:
            self.view.fit()
        self.select(keep if keep in self.graph.nodes else None, reveal=transform is None)

    def set_stale(self, reason: str):
        self.stale = True
        self.details.setEnabled(False)
        self.status.setText(f'STALE: {reason}. The graph is the last recorded board; its links are off until a '
                            f'refresh succeeds.')

    def _draw(self):
        self.scene.blockSignals(True)
        self.scene.clear()
        self._items = {}
        g = self.graph
        theme = self._theme()
        for node in g.nodes.values():
            item = NodeItem(node, theme)
            item.setPos(node.column * (NODE_W + GAP_X), node.row * (NODE_H + GAP_Y))
            self.scene.addItem(item)
            self._items[node.name] = item
        edge_pen = QPen(QColor('#64748B'), 1.4)
        self.edge_paths, self.edge_lanes = {}, {}
        lanes: dict = {}                    # (column, gap y) -> how many edges already pass there
        bottom = max((item.pos().y() for item in self._items.values()), default=0) + NODE_H
        below = 0
        for d, t in g.edges:
            a, b = self._items[d], self._items[t]
            start = a.pos() + QPointF(NODE_W, NODE_H / 2)
            end = b.pos() + QPointF(0, NODE_H / 2)
            if end.x() <= start.x():            # a cycle's edge back: below the whole graph, down and up in gaps
                below += 1
                low = bottom + GAP_Y / 2 + below * LANE
                path = QPainterPath(start)
                for point in (QPointF(start.x() + GAP_X / 3, start.y()), QPointF(start.x() + GAP_X / 3, low),
                              QPointF(end.x() - GAP_X / 3, low), QPointF(end.x() - GAP_X / 3, end.y()), end):
                    path.lineTo(point)
                self.edge_lanes[(d, t)] = [('below', low)]
            else:
                path = QPainterPath(start)
                via = self._detour(g.nodes[d], g.nodes[t], start, end, lanes)
                self.edge_lanes[(d, t)] = [(round(p.x()), round(p.y())) for p in via[::2]]
                points = [start, *via, end]
                for p0, p1 in zip(points, points[1:]):
                    mid = (p0.x() + p1.x()) / 2
                    path.cubicTo(QPointF(mid, p0.y()), QPointF(mid, p1.y()), p1)
            self.edge_paths[(d, t)] = path
            line = QGraphicsPathItem(path)
            line.setPen(edge_pen)
            line.setZValue(-1)
            self.scene.addItem(line)
            arrow = QGraphicsPolygonItem(QPolygonF([end, end + QPointF(-8, -4), end + QPointF(-8, 4)]))
            arrow.setBrush(QBrush(edge_pen.color()))
            arrow.setPen(QPen(Qt.NoPen))
            self.scene.addItem(arrow)
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-30, -30, 30, 30))
        self.scene.blockSignals(False)
        self.view.graph = g
        self.node_list.blockSignals(True)
        self.node_list.clear()
        for node in sorted(g.nodes.values(), key=lambda n: (n.column, n.row)):
            item = QListWidgetItem(node.summary)
            item.setData(Qt.UserRole, node.name)
            self.node_list.addItem(item)
        self.node_list.blockSignals(False)

    @staticmethod
    def _gap_y(row: int) -> float:
        """The y of the gap above a row (row 0: above the first node)."""
        return row * (NODE_H + GAP_Y) - GAP_Y / 2

    def _detour(self, src: gm.Node, dst: gm.Node, start: QPointF, end: QPointF, lanes: dict) -> list:
        """Waypoints for an edge that skips columns: through each column in between at the gap between rows nearest
        its straight line, so it never runs behind a task it doesn't depend on."""
        points = []
        span = dst.column - src.column
        for column in range(src.column + 1, dst.column):
            rows = len(self.graph.column(column))
            x = column * (NODE_W + GAP_X) + NODE_W / 2
            straight = start.y() + (end.y() - start.y()) * (column - src.column) / span
            gap = min((self._gap_y(r) for r in range(rows + 1)), key=lambda gy: abs(gy - straight))
            k = lanes.get((column, gap), 0)
            lanes[(column, gap)] = k + 1
            y = gap + (k + 1) // 2 * LANE * (1 if k % 2 else -1)       # 0, +5, -5, +10, -10 …
            points += [QPointF(x - NODE_W / 2, y), QPointF(x + NODE_W / 2, y)]     # bends only between columns
        return points

    # ------------------------------------------------------------ selection
    def selected(self) -> str | None:
        return self.view.current

    def select(self, name: str | None, *, reveal: bool = True):
        """Select a task in the graph and the list, and show its details. reveal: scroll it into view (not on a
        refresh, which keeps the viewport the engineer left)."""
        self.view.current = name
        self.scene.blockSignals(True)
        self.scene.clearSelection()
        if name in self._items:
            self._items[name].setSelected(True)
            if reveal:
                self.view.ensureVisible(self._items[name], 40, 40)
        self.scene.blockSignals(False)
        self.node_list.blockSignals(True)
        self.node_list.setCurrentRow(next((i for i in range(self.node_list.count())
                                           if self.node_list.item(i).data(Qt.UserRole) == name), -1))
        self.node_list.blockSignals(False)
        self._show_details(name)

    def _scene_selected(self):
        items = [i for i in self.scene.selectedItems() if isinstance(i, NodeItem)]
        if items and items[0].name != self.view.current:
            self.select(items[0].name)

    def _list_selected(self, current, _previous):
        if current is not None:
            self.select(current.data(Qt.UserRole))

    def _show_details(self, name):
        self.details.clear()
        if not name or self.graph is None:
            self.details.addItem(QListWidgetItem('Select a task in the graph or the list.'))
            return
        theme = self._theme()
        lines = rv.details(self.remaster, self.graph, name) + \
            [rv.Line('Ask AI', heading=True), rv.Line('Attach this stage as AI evidence', ('remaster-evidence', name))] \
            if self.remaster is not None else gm.details(self.snapshot, self.graph, name)
        for line in lines:
            item = QListWidgetItem(line.text if line.heading else '    ' + line.text)
            if line.heading:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            item.setData(Qt.UserRole, line.target)
            colors = status_colors({'fail': 'failed', 'warn': 'open'}.get(line.tone), theme)
            if colors is not None:
                item.setForeground(colors[1])
            self.details.addItem(item)

    def _open(self, target):
        if self.remaster is not None and target and target[0] == 'task':     # a stage opens nothing more
            return
        if target and not self.stale:
            self._open_target(target)
