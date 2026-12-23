"""Property histograms and the porosity-permeability crossplot with Core's statistics (M0D.4, #141; G04/G05).

Core's own answers (tools/record_geo_distribution_fixture.py, Core #500 and #502) for two models:
  imported  M0D.3's 3x2x2 grid through Core's grid import: layer 2 inactive (6 of 12 cells), PORO 0.45 and
            PERMX 25,000 mD outliers, no cell geometry (weight by cell only)
  built     a model Core builds from its synthetic tops and logs: pore-volume weight, log samples
Studio draws Core's bins and lists Core's numbers; it computes none of them.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox

from arsnt_studio.plot_canvas import NativePlotCanvas, decode_figure
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-distributions.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'


def _replay(model):
    r = Replay(FIXTURE)
    r.calls = [c for c in r.calls if c['model'] == model]
    return r


@pytest.fixture
def imported():
    r = _replay('imported')
    yield r
    r.close()


@pytest.fixture
def built():
    r = _replay('built')
    yield r
    r.close()


def _workbench(qtbot, core):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1200, 820)
    w.show()
    w.set_active(True)
    w.attach_client(core.client, 1)
    return w


def _open(w, fig):
    w.view_combo.setCurrentText(fig)


def _items(box: QComboBox):
    return [(box.itemText(i), box.itemData(i)) for i in range(box.count())]


def _stats(w):
    out = {}
    for i in range(w.stats_table.topLevelItemCount()):
        it = w.stats_table.topLevelItem(i)
        out.setdefault(it.text(0).strip(), it.text(1))
    return out


def _recorded(core, fig, **spec):
    return next(c['response'] for c in core.calls if c['path'] == '/api/view' and c['body']['spec']['fig'] == fig
                and all(c['body']['spec'].get(k) == v for k, v in spec.items()))


def test_controls_offer_only_what_core_lists(qtbot, imported, built):
    w = _workbench(qtbot, imported)
    _open(w, 'distributions')
    assert _items(w._arg_widgets['weight']) == [('By cell', 'cells')]           # no geometry: no pore volume
    assert w._arg_widgets['kw'].currentText() == 'PORO' and not w._arg_widgets['log'].isChecked()
    assert imported.views()[-1] == {'fig': 'distributions', 'version_id': 1, 'kw': 'PORO', 'weight': 'cells',
                                    'log': False}
    _open(w, 'poroperm')
    assert _items(w._arg_widgets['color_by']) == [('None', '')] and not w._arg_widgets['color_by'].isEnabled()
    assert imported.views()[-1] == {'fig': 'poroperm', 'version_id': 1}           # "None" sends no color_by
    b = _workbench(qtbot, built)
    _open(b, 'distributions')
    assert _items(b._arg_widgets['weight']) == [('By cell', 'cells'), ('Pore volume', 'pore_volume')]


def test_a_permeability_takes_cores_log_default(qtbot, imported):
    w = _workbench(qtbot, imported)
    _open(w, 'distributions')
    w._arg_widgets['kw'].setCurrentText('PERMX')
    assert w._arg_widgets['log'].isChecked() and imported.views()[-1]['log'] is True
    w._arg_widgets['log'].setChecked(False)
    assert imported.views()[-1] == {'fig': 'distributions', 'version_id': 1, 'kw': 'PERMX', 'weight': 'cells',
                                    'log': False}


def test_bars_are_drawn_at_cores_bins_without_studio_binning(qtbot, built):
    w = _workbench(qtbot, built)
    _open(w, 'distributions')
    w._arg_widgets['weight'].setCurrentIndex(1)                                  # pore volume
    res = _recorded(built, 'distributions', kw='PORO', weight='pore_volume')
    bins = res['stats']['bins']
    fig = decode_figure(w.canvas._figure)
    model = fig['data'][0]
    rects = NativePlotCanvas._bar_rects(model)
    edges = bins['edges']
    assert [(round(a, 12), round(b, 12)) for a, b, _ in rects] == \
        [(round(a, 12), round(b, 12)) for a, b in zip(edges[:-1], edges[1:])]   # Core's edges, exactly
    assert [h for _, _, h in rects] == bins['model']
    assert [t['type'] for t in fig['data']] == ['bar', 'bar']                    # model cells and log samples
    w.canvas.grab()                                                              # draws without error


def test_the_panel_lists_cores_numbers_exactly(qtbot, imported):
    w = _workbench(qtbot, imported)
    _open(w, 'distributions')
    st = _recorded(imported, 'distributions', kw='PORO', weight='cells')['stats']['stats']
    rows = _stats(w)
    assert rows['Active cells with a value'] == f"{st['count']:,}" == '6'          # not the 12 cells of the grid
    assert rows['Inactive cells'] == '6' and rows['Active cells missing a value'] == '0'
    for label, key in (('Mean', 'mean'), ('P10', 'P10'), ('P90', 'P90'), ('Max', 'max')):
        assert rows[label] == f'{st[key]:.6g}'
    assert rows['Percentiles'] == st['percentiles'] and "'linear'" in rows['Percentiles']
    assert rows['Weight'] == 'By cell'
    assert rows["Outside QC limit: above 0.4 (check 'Porosity within 0-0.4')"] == '1'
    assert w.stats_table.isVisible()
    _open(w, 'layer_map')
    assert not w.stats_table.isVisible()


def test_the_crossplot_panel_and_a_missing_key(qtbot, imported):
    w = _workbench(qtbot, imported)
    _open(w, 'poroperm')
    rows = _stats(w)
    assert rows['Cells drawn'] == '6' and rows['Which cells'] == 'every drawable cell' and rows['Drawing cap'] == '4,000'
    st = _recorded(imported, 'poroperm')['stats']
    assert rows['Inactive cells'] == f"{st['cells']['inactive']:,}"
    # a key Core didn't send, and an answer from before #500: said, never filled in
    for c in imported.calls:
        if c['path'] == '/api/view' and c['body']['spec']['fig'] == 'poroperm':
            c['response'] = copy.deepcopy(c['response'])
            del c['response']['stats']['cells']['cap']
    w._fetch_and_render_view()
    assert _stats(w)['Drawing cap'] == 'not given by Core'
    for c in imported.calls:
        if c['path'] == '/api/view' and c['body']['spec']['fig'] == 'poroperm':
            del c['response']['stats']
    w._fetch_and_render_view()
    assert _stats(w) == {'Statistics': 'not given by Core (this Core predates #500)'}


def test_a_crossplot_click_pins_the_cell_core_locates(qtbot, imported):
    w = _workbench(qtbot, imported)
    _open(w, 'poroperm')
    click = next(c for c in imported.calls if c['path'] == '/api/locate')
    w._on_canvas_clicked('cells', click['body']['point'])
    assert w._active_anchor == {'cell': [2, 1, 1], 'kw': 'PERMX'}
    assert w.section_i_btn.isVisible() and w.section_j_btn.isVisible()          # M0D.1's sections through it


def test_a_refused_crossplot_point_pins_nothing_and_says_why(qtbot, imported):
    w = _workbench(qtbot, imported)
    _open(w, 'poroperm')
    for c in imported.calls:
        if c['path'] == '/api/locate':
            c['status'], c['response'] = 400, {'ok': False, 'code': 'INVALID_INPUT',
                                               'message': 'locate: the point does not match this revision'}
    point = next(c for c in imported.calls if c['path'] == '/api/locate')['body']['point']
    w._on_canvas_clicked('cells', point)
    assert w._active_anchor is None and 'does not match this revision' in w.selection_notice.text()


def test_the_selection_carries_and_a_missing_weight_is_said(qtbot, built, imported):
    meta_built = next(c['response'] for c in built.calls if c['path'].startswith('/api/meta'))
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    spec = {'fig': 'distributions', 'kw': 'PERMX', 'weight': 'pore_volume', 'log': True}
    assert w._checked_selection(spec, meta_built, True) == spec and not w.selection_notice.text()
    meta_imp = next(c['response'] for c in imported.calls if c['path'].startswith('/api/meta'))
    kept = w._checked_selection(spec, meta_imp, True)
    assert kept == {'fig': 'distributions', 'kw': 'PERMX', 'log': True}          # Core's default weight instead
    assert 'the pore volume weight is not available in this revision' in w.selection_notice.text()
    w._checked_selection({'fig': 'poroperm', 'color_by': 'SATNUM'}, meta_imp, True)
    assert 'region keyword SATNUM is not in this revision' in w.selection_notice.text()


def test_region_colouring_is_offered_when_core_lists_one(qtbot, imported):
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response']['distributions']['color_by'] = ['SATNUM']
    w = _workbench(qtbot, imported)
    _open(w, 'poroperm')
    box = w._arg_widgets['color_by']
    assert _items(box) == [('None', ''), ('SATNUM', 'SATNUM')] and box.isEnabled()
    assert w._build_spec() == {'fig': 'poroperm', 'version_id': 1}
    box.setCurrentIndex(1)
    assert w._build_spec() == {'fig': 'poroperm', 'version_id': 1, 'color_by': 'SATNUM'}


def test_comments_on_a_distribution_view_store_cores_spec(qtbot, imported):
    w = _workbench(qtbot, imported)
    _open(w, 'distributions')
    w.comment_input.setText('Porosity tail above 0.4')
    w._post_comment()
    (posted,) = imported.posted
    assert posted['view'] == {'fig': 'distributions', 'version_id': 1, 'kw': 'PORO', 'weight': 'cells', 'log': False}
    assert 'stats' not in str(posted)


def test_bar_rects_need_a_numeric_bar_per_point():
    assert NativePlotCanvas._bar_rects({'x': [1.0, 2.0], 'y': [0.5, 0.5], 'width': [1.0, 1.0]}) == \
        [(0.5, 1.5, 0.5), (1.5, 2.5, 0.5)]
    assert NativePlotCanvas._bar_rects({'x': [1.0], 'y': [2.0], 'width': 0.4}) == [(0.8, 1.2, 2.0)]
    assert NativePlotCanvas._bar_rects({'x': ['a'], 'y': [1.0]}) is None           # drawn as points, as before
    assert NativePlotCanvas._bar_rects({'x': [1.0], 'y': [2.0], 'width': 1, 'orientation': 'h'}) is None


@pytest.mark.real_core
def test_live_core_distributions(qtbot, tmp_path):
    """Core's live ReviewApp on the imported grid: the histogram's counts and a crossplot click."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_distribution_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    (cfg, vid), _built = rec.build(tmp_path)
    app = ReviewApp(cfg, vid, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), vid)
        _open(w, 'distributions')
        assert _stats(w)['Active cells with a value'] == '6' and _stats(w)['Inactive cells'] == '6'
        _open(w, 'poroperm')
        cells = next(t for t in decode_figure(w.canvas._figure)['data'] if t['meta']['role'] == 'cells')
        w._on_canvas_clicked('cells', {'x': cells['x'][0], 'y': cells['y'][0], 'text': cells['text'][0]})
        assert w._active_anchor['cell'] == [int(v) for v in cells['text'][0].split(',')]
    finally:
        srv.shutdown()
        app.con.close()
