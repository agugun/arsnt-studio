"""Emptying a large table without a freeze (#344)."""
from __future__ import annotations

from PySide6.QtWidgets import QTreeWidget


def clear_tree(tree: QTreeWidget) -> None:
    """tree.clear(), with its current row given up first: Qt otherwise moves it row by row as the rows go, about 1 s
    for 2,800 rows and far more when shown with columns fitted to their contents."""
    tree.setCurrentItem(None)
    tree.clear()
