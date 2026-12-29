"""Tests for Init QC pore-volume and active-cell depth profile plot (#292)."""
from __future__ import annotations

import copy

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc_views import _full


def test_pore_volume_depth_figure_builds_two_panel_plot_with_contacts():
    ds = _full()
    regions = idata.depth_profile_regions(ds)
    assert regions
    fig = idata.pore_volume_depth_figure(ds, regions[0])
    assert fig is not None
    names = [t['name'] for t in fig['data']]
    assert names == ['Pore Volume', 'Active Cells']
    # Depth axis is inverted (depth down)
    y_range = fig['layout']['yaxis']['range']
    assert y_range[0] > y_range[1]
    assert fig['layout']['shapes']  # stored contacts drawn


def test_pore_volume_depth_figure_returns_none_when_unavailable():
    ds = copy.deepcopy(_full())
    ds['depth_profiles'] = {'status': 'unavailable', 'reason': 'no_init_view', 'regions': []}
    assert idata.pore_volume_depth_figure(ds, 1) is None


def test_native_init_view_shows_pore_volume_by_depth_tab(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)

    tab_titles = [view.plot_tabs.tabText(i) for i in range(view.plot_tabs.count())]
    assert 'Pore Volume by Depth' in tab_titles

    ds = _full()
    view.set_dataset(ds)
    assert view.pv_region_combo.count() == len(idata.depth_profile_regions(ds))
    assert view.pv_depth_canvas._figure is not None

    # Switching to an unavailable depth_profiles dataset clears cleanly
    empty = copy.deepcopy(ds)
    empty['depth_profiles'] = {'status': 'unavailable', 'reason': 'no_init_view', 'regions': []}
    view.set_dataset(empty)
    assert view.pv_region_combo.count() == 0
    assert 'unavailable' in view.pv_depth_note.text()
