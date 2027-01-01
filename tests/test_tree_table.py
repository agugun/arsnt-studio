"""Emptying a table gives up its current row first, so Qt doesn't move it row by row (#344)."""
import importlib
import inspect
import re

import pytest
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

from arsnt_studio.tree_table import clear_tree


def test_the_current_row_moves_once_however_many_rows_go(qtbot):
    tree = QTreeWidget()
    qtbot.addWidget(tree)
    tree.addTopLevelItems([QTreeWidgetItem([str(i)]) for i in range(300)])
    tree.show()
    tree.setCurrentItem(tree.topLevelItem(200))
    moves = []
    tree.currentItemChanged.connect(lambda now, _before: moves.append(now))
    clear_tree(tree)
    assert tree.topLevelItemCount() == 0 and moves == [None]


@pytest.mark.parametrize('view', ['sim_view', 'well_view'])
def test_the_large_result_pages_empty_their_tables_this_way(view):
    source = inspect.getsource(importlib.import_module(f'arsnt_studio.{view}'))
    assert 'clear_tree(' in source and not re.search(r'(_table|\btbl)\.clear\(\)', source)
