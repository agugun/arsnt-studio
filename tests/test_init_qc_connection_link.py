"""Tests for linking Init QC well connections and repeated cells to the Geo spatial viewer (#291)."""
from __future__ import annotations

import copy

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc_coverage_connections import _ds


def _sample_dataset(*, with_geo: bool = True) -> dict:
    ds = copy.deepcopy(_ds())
    ds['deck'] = {'id': 14, 'name': 'SPE1_DECK', 'status': 'validated'}
    if with_geo:
        ds['components'] = [
            {'kind': 'fluid', 'model_name': 'F1', 'version': 1, 'version_id': 3, 'status': 'approved'},
            {'kind': 'geo', 'model_name': 'G1', 'version': 2, 'version_id': 7, 'status': 'approved'},
        ]
    else:
        ds['components'] = [
            {'kind': 'fluid', 'model_name': 'F1', 'version': 1, 'version_id': 3, 'status': 'approved'},
        ]
    return ds


def test_geo_version_id_helper():
    assert idata.geo_version_id(_sample_dataset(with_geo=True)) == 7
    assert idata.geo_version_id(_sample_dataset(with_geo=False)) is None
    assert idata.geo_version_id({'components': [{'kind': 'geo', 'version_id': True}]}) is None
    assert idata.geo_version_id({'components': [{'kind': 'geo', 'version_id': 0}]}) is None


def test_connection_and_repeated_cell_emit_open_geo_cell(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    emitted: list[tuple[int, list[int], str]] = []
    view.open_geo_cell.connect(lambda vid, ijk, src: emitted.append((vid, ijk, src)))

    ds = _sample_dataset(with_geo=True)
    view.set_dataset(ds)

    assert view.open_connection_geo_btn.isEnabled() is False
    assert view.connections_table.topLevelItemCount() >= 1

    # Select first connection row and click button
    first = view.connections_table.topLevelItem(0)
    view.connections_table.setCurrentItem(first)
    assert view.open_connection_geo_btn.isEnabled() is True
    view.open_connection_geo_btn.click()

    assert len(emitted) == 1
    vid, ijk, label = emitted[0]
    assert vid == 7
    assert len(ijk) == 3 and all(type(x) is int and x >= 1 for x in ijk)
    assert 'Deck #14' in label

    # Double-clicking a repeated cell row also emits open_geo_cell
    if view.repeated_cells_table.topLevelItemCount() >= 1:
        rep = view.repeated_cells_table.topLevelItem(0)
        view.repeated_cells_table.setCurrentItem(rep)
        assert view.open_connection_geo_btn.isEnabled() is True
        view.repeated_cells_table.itemDoubleClicked.emit(rep, 0)
        assert len(emitted) == 2
        assert emitted[1][0] == 7


def test_button_disabled_when_geo_component_missing(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    emitted = []
    view.open_geo_cell.connect(lambda *args: emitted.append(args))

    ds = _sample_dataset(with_geo=False)
    view.set_dataset(ds)

    first = view.connections_table.topLevelItem(0)
    view.connections_table.setCurrentItem(first)
    assert view.open_connection_geo_btn.isEnabled() is False
    assert 'Geo model version' in view.open_connection_geo_btn.toolTip()
    view.connections_table.itemDoubleClicked.emit(first, 0)
    assert emitted == []
