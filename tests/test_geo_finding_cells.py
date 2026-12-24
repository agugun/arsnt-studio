"""A geo QC finding located in the spatial viewer (M0D.3, #139).

Core's own answers for a synthetic 3x2x2 corner-point grid imported by Core's grid import, whose import QC notebook
wrote the findings (tools/record_geo_finding_fixture.py):
  Porosity within 0-0.4           warn  cells [[2, 1, 1]]
  Permeability up to 20,000 mD    warn  cells [[3, 1, 1]]
  kv/kh at most 1                 warn  cells [[1, 2, 1]]
  Every layer has active cells    warn  layers [2]
v2 is the same import with "affects" taken out: a report from before #497. The views of an imported grid are on cell
indices; one layer map of a model Core built from tops and logs gives physical axes.
"""
import importlib.util
import threading
from pathlib import Path

import pytest

from arsnt_studio.plot_canvas import decode_figure
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay, recorded

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-findings-3x2x2.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'
VERSIONS = [{'kind': 'geo', 'model_name': 'SynthImport', 'version': n, 'status': 'qc_ready', 'version_id': n}
            for n in (1, 2)]
PORO = 'properties: Porosity within 0-0.4'
KVKH = 'properties: kv/kh at most 1'
LAYERS = 'volumes: Every layer has active cells'


@pytest.fixture
def core():
    r = Replay(FIXTURE)
    yield r
    r.close()


def _workbench(qtbot, core, vid):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1200, 760)
    w.show()
    w.set_active(True)
    w.set_model_versions(VERSIONS)
    w.select_model_version('geo', vid)

    def load(kind, version_id, _label):
        w._reset_session_view()
        w.attach_client(core.client, version_id)
    w.open_requested.connect(load)
    w.attach_client(core.client, vid)
    return w


def _row(w, key):
    for r in range(w.findings_table.rowCount()):
        if f'{w.findings_table.item(r, 0).text()}: {w.findings_table.item(r, 1).text()}' == key:
            return r
    raise AssertionError(f'no finding {key}')


def _click(w, key):
    w._on_finding_clicked(_row(w, key), 0)


def _overlay(w):
    return [t for t in w.canvas._figure.get('data') or [] if (t.get('meta') or {}).get('studio_overlay')]


def _targets(w):
    return [w.finding_target_combo.itemText(i) for i in range(w.finding_target_combo.count())]


def test_a_finding_says_what_core_recorded_it_is_about(qtbot, core):
    w = _workbench(qtbot, core, 1)
    _click(w, PORO)
    assert w.finding_affects_label.text().startswith('About: 1 cell')
    assert _targets(w) == ['Cell I 2, J 1, K 1'] and w.finding_nav.isVisible()
    assert w._active_anchor == {'finding': PORO}                    # the comment anchor is unchanged
    _click(w, LAYERS)
    assert w.finding_affects_label.text() == 'About: layer 2' and _targets(w) == ['Layer 2']
    _click(w, 'grid: Active cells')                                 # a pass records nothing and says nothing
    assert not w.finding_affects_label.isVisible() and not w.finding_nav.isVisible()


def test_a_report_from_before_497_says_cells_are_not_recorded(qtbot, core):
    w = _workbench(qtbot, core, 2)
    _click(w, PORO)
    assert w.finding_affects_label.text() == 'Cells not recorded in this QC report (run QC again to record them)'
    assert not w.finding_nav.isVisible() and not _overlay(w)
    _click(w, 'volumes: Pore volume')
    assert not w.finding_affects_label.isVisible()                  # never "no cells" for a pass


def test_a_cell_opens_its_layer_pinned_and_is_marked_at_cores_cell_centre(qtbot, core):
    w = _workbench(qtbot, core, 1)
    _click(w, KVKH)
    w.finding_next_btn.click()
    assert w._current_spec['fig'] == 'layer_map' and w._current_spec['layer'] == 1
    assert w._active_anchor['cell'] == [1, 2, 1]
    assert w.section_i_btn.isVisible() and w.section_j_btn.isVisible()     # M0D.1's sections through it
    layer = next(t for t in decode_figure(w.canvas._figure)['data'] if (t.get('meta') or {}).get('role') == 'layer')
    (mark,) = _overlay(w)
    assert (mark['x'], mark['y']) == ([layer['x'][0]], [layer['y'][1]])     # Core's own centre of I 1, J 2
    assert 'role' not in mark['meta']                               # a click there still reaches Core's trace
    assert '1 of the listed cells on layer 1' in w.finding_affects_label.text()


def test_markers_show_only_on_the_layer_and_section_that_hold_the_cell(qtbot, core):
    w = _workbench(qtbot, core, 1)
    _click(w, KVKH)
    w.finding_next_btn.click()
    w._arg_widgets['layer'].setValue(2)                             # the cell is in layer 1
    assert not _overlay(w) and 'none of the listed cells on layer 2' in w.finding_affects_label.text()
    w.view_combo.setCurrentText('section')                          # along I through row J 2: holds (1, 2, 1)
    w._restore_controls({'fig': 'section', 'along': 'x', 'cell': [1, 2], 'kw': 'PORO'})
    w._fetch_and_render_view()
    (mark,) = _overlay(w)
    sec = next(t for t in decode_figure(w.canvas._figure)['data'] if (t.get('meta') or {}).get('role') == 'section')
    assert mark['x'] == [sec['x'][0]] and mark['y'] == [1]
    w._restore_controls({'fig': 'section', 'along': 'x', 'cell': [1, 1], 'kw': 'PORO'})
    w._fetch_and_render_view()                                      # row J 1 does not hold it
    assert not _overlay(w) and 'none of the listed cells on row J 1' in w.finding_affects_label.text()


def test_previous_next_step_through_cores_order_and_a_layer_opens_its_map(qtbot, core):
    w = _workbench(qtbot, core, 1)
    _click(w, LAYERS)
    w.finding_next_btn.click()
    assert w._current_spec['fig'] == 'layer_map' and w._current_spec['layer'] == 2
    assert w._active_anchor == {'finding': LAYERS}                  # a layer is not a cell: nothing new is pinned
    w._finding_targets = [{'cell': c, 'label': str(c)} for c in ([3, 1, 1], [1, 2, 1], [2, 2, 2])]
    w.finding_target_combo.clear()
    w.finding_target_combo.addItems([t['label'] for t in w._finding_targets])
    w.finding_target_combo.setCurrentIndex(-1)
    seen = []
    for _ in range(4):
        w.finding_next_btn.click()
        seen.append(w._active_anchor['cell'])
    assert seen == [[3, 1, 1], [1, 2, 1], [2, 2, 2], [3, 1, 1]]
    w.finding_prev_btn.click()
    assert w._active_anchor['cell'] == [2, 2, 2]


def test_a_truncated_record_says_how_many_are_listed():
    f = {'area': 'properties', 'check': 'x', 'status': 'warn',
         'affects': {'cells': {'count': 1200, 'ijk': [[1, 1, 1]] * 1000, 'truncated': True}, 'wells': ['W1', 'W2'],
                     'zones': ['TopRes']}}
    assert NativeQCWorkbench._finding_summary(f) == \
        'About: 1,200 cells (first 1,000 listed); wells W1, W2; zone TopRes'


def test_markers_use_cores_physical_cell_centres(qtbot):
    phys = recorded(FIXTURE)['physical']
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w._meta = phys['meta']
    spec = phys['view']['spec']
    w._finding = {'area': 'a', 'check': 'c', 'status': 'warn'}
    w._finding_targets = [{'cell': [3, 7, spec['layer']]}, {'cell': [1, 1, spec['layer'] + 1]}]
    fig = decode_figure(phys['view']['figure'])
    layer = next(t for t in fig['data'] if t['meta']['role'] == 'layer')
    xs, ys, note = w._overlay_points(fig, spec)
    assert (xs, ys) == ([layer['x'][2]], [layer['y'][6]])          # Core's centres, in metres, not indices
    assert xs[0] > 100 and note == f"1 of the listed cells on layer {spec['layer']}"


def test_a_figure_without_a_position_per_cell_marks_nothing(qtbot):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w._meta = {'grid': [3, 2, 2]}
    w._finding_targets = [{'cell': [1, 1, 1]}]
    depth_section = {'data': [{'type': 'heatmap', 'x': [0, 50, 100, 150], 'y': [2000.0, 2010.0, 2020.0],
                               'meta': {'role': 'section'}}]}
    assert w._overlay_points(depth_section, {'fig': 'section', 'cell': [1, 1], 'along': 'x'})[:2] == ([], [])
    assert w._overlay_points({'data': []}, {'fig': 'well'}) == ([], [], 'cells are marked on layer maps and by-layer sections')


def test_posting_a_comment_is_unchanged_and_keeps_the_finding(qtbot, core):
    w = _workbench(qtbot, core, 1)
    _click(w, PORO)
    w.comment_input.setText('Porosity of 0.45 looks like a typo')
    w._post_comment()                                                 # the finding's own anchor, as before
    _click(w, PORO)
    w.finding_next_btn.click()
    w.comment_input.setText('This cell')
    w._post_comment()                                                 # a cell from the list: an IJK anchor
    first, second = core.posted
    assert first['anchor'] == {'finding': PORO}
    assert second['anchor'] == {'cell': [2, 1, 1], 'kw': second['view']['kw']} and second['view']['layer'] == 1
    assert 'overlay' not in str(core.posted) and 'studio' not in str(core.posted)   # Studio's markers stay local
    assert w._finding_key(w._finding) == PORO and len(_overlay(w)) == 1          # Core's reload keeps it


def test_another_revision_starts_without_the_finding(qtbot, core):
    w = _workbench(qtbot, core, 1)
    _click(w, PORO)
    w._reset_session_view()                        # what opening another revision does
    w.attach_client(core.client, 2)
    assert w._finding is None and not w.finding_affects_label.isVisible() and not _overlay(w)


@pytest.mark.real_core
def test_live_core_finding_cells(qtbot, tmp_path):
    """Findings written by Core's live import QC, located from Studio through Core's live ReviewApp."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('record_geo_finding_fixture', TOOLS / 'record_geo_finding_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, (v1, _v2) = rec.build(tmp_path)
    app = ReviewApp(cfg, v1, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v1)
        _click(w, PORO)
        w.finding_next_btn.click()
        assert w._current_spec['layer'] == 1 and w._active_anchor['cell'] == [2, 1, 1]
        assert len(_overlay(w)) == 1
    finally:
        srv.shutdown()
        app.con.close()
