"""One Export menu in place of a row of export buttons (#333). Every QC page shares one stack, as wide as its widest
page: a row of six or nine buttons made all of them wider than the default window."""
from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QPushButton, QWidget


class ExportMenuButton(QPushButton):
    """Available when at least one of its exports is."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__('Export', parent)
        self.exports = QMenu(self)
        self.exports.setToolTipsVisible(True)
        self.setMenu(self.exports)
        self.setEnabled(False)

    def add(self, text: str, tip: str, slot) -> QAction:
        action = self.exports.addAction(text)
        action.setToolTip(tip)
        action.setEnabled(False)
        action.triggered.connect(lambda _checked=False: slot())
        action.changed.connect(lambda: self.setEnabled(any(a.isEnabled() for a in self.exports.actions())))
        return action
