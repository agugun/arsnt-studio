"""Geo review comments and views linked both ways (M0D.2, #135).

Core's own answers for the synthetic 2x2x2 model of M0D.1 with three comments posted on v1 through Core's
ReviewApp (tools/record_geo_comment_fixture.py):
  #1  cell (2, 2, 2) PORO, inactive, made on the PORO layer-2 map
  #2  cell (1, 2, 1) PERMX, made on the PERMX section along J through column I 1
  #3  the model in general, no view
v2 has PORO only. Core lists every version's comments and draws pins only on the version they were made on.
"""
import importlib.util
import threading
from pathlib import Path

import pytest

from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-comments-2x2x2.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'
VERSIONS = [{'kind': 'geo', 'model_name': 'Synth2x2x2', 'version': n, 'status': 'draft', 'version_id': n}
            for n in (1, 2)]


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

    def load(kind, version_id, _label):            # the real path restarts Core for that revision
        w._reset_session_view()
        w.attach_client(core.client, version_id)
    w.open_requested.connect(load)
    w.attach_client(core.client, vid)
    return w


def _ids(w):
    return [w.comments_table.item(r, 0).text() for r in range(w.comments_table.rowCount())]


def test_a_cell_comment_opens_on_the_view_it_was_made_on(qtbot, core):
    w = _workbench(qtbot, core, 1)
    assert _ids(w) == ['1', '2', '3']                                   # all made on this revision
    w.select_comment(1)
    assert w.comment_view_label.text() == 'Made on layer_map · cell 2,2,2 PORO'
    assert w.show_comment_btn.isEnabled() and not w.open_comment_rev_btn.isVisible()
    w.show_comment_btn.click()
    assert w.view_combo.currentText() == 'layer_map'
    assert core.views()[-1] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'PORO', 'layer': 2, 'log': False}
    assert w._active_anchor == {'cell': [2, 2, 2], 'kw': 'PORO'}
    assert w.anchor_label.text() == 'Pinned: cell 2,2,2 PORO'
    assert w.cell_info_label.text() == 'Core cell (I 2, J 2, K 2)'       # no values: the comment carries none
    assert not w.selection_notice.isVisible()
    pins = [t for t in w.canvas._figure['data'] if (t.get('meta') or {}).get('role') == 'pins']
    assert pins and pins[0]['text'] == ['#1']                           # Core's own pin for it
    w.section_i_btn.click()                                             # M0D.1's navigation from the pin
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PORO', 'along': 'x', 'cell': [2, 2],
                                'log': False}
    assert w.pinned_evidence()['source'] == 'ARSNT review comment #1 (Core)'


def test_a_section_comment_restores_its_cell_and_orientation(qtbot, core):
    w = _workbench(qtbot, core, 1)
    w.select_comment(2)
    w.show_comment_btn.click()
    assert w.view_combo.currentText() == 'section'
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PERMX', 'along': 'y', 'cell': [1, 2],
                                'log': False}
    assert (w._arg_widgets['cell_i'].value(), w._arg_widgets['cell_j'].value()) == (1, 2)
    assert w._active_anchor == {'cell': [1, 2, 1], 'kw': 'PERMX'}


def test_a_comment_without_a_view_says_so(qtbot, core):
    w = _workbench(qtbot, core, 1)
    w.select_comment(3)
    assert w.comment_view_label.text() == 'No view was stored with this comment.'
    assert w.show_comment_btn.isVisible() and not w.show_comment_btn.isEnabled()
    before = list(core.views())
    w.show_comment_on_view(w._comment_by_id(3))
    assert core.views() == before and w.selection_notice.text() == 'No view was stored with this comment.'
    finding = {'id': 9, 'anchor': {'finding': 'Grid: dims'}, 'view': None, 'version_id': 1}
    assert w._comment_view_spec(finding) == (None, 'About a QC finding or free text: no view to open.')
    foreign = {'id': 9, 'anchor': {}, 'view': {'fig': 'surfaces'}, 'version_id': 1}
    assert 'does not offer' in w._comment_view_spec(foreign)[1]


def test_a_pin_click_selects_its_comment(qtbot, core):
    w = _workbench(qtbot, core, 1)
    w._arg_widgets['kw'].setCurrentText('PORO')
    w._arg_widgets['layer'].setValue(2)
    w._on_canvas_clicked('pins', {'x': 2.0, 'y': 2.0, 'text': '#1', 'curveNumber': 1})
    assert w._selected_comment()['id'] == 1
    assert 'Inactive cell: confirm the pinch-out is intended' in w.thread_view.toPlainText()
    assert w._active_anchor is None                                     # a pin selects; it does not re-anchor
    w._arg_widgets['kw'].setCurrentText('PERMX')
    w._arg_widgets['layer'].setValue(1)
    w._on_canvas_clicked('pins', {'x': 1.0, 'y': 2.0, 'text': '#2', 'curveNumber': 1})
    assert w._selected_comment()['id'] == 2

    w._client = type('C', (), {'locate': lambda self, spec, role, point: {'comment': 99, 'ok': True}})()
    w._on_canvas_clicked('pins', {'x': 1.0, 'y': 1.0, 'text': '#99'})
    assert w._selected_comment()['id'] == 2 and 'Comment #99 is not listed' in w.selection_notice.text()


def test_another_revisions_comment_is_shown_here_with_what_this_revision_lacks(qtbot, core):
    w = _workbench(qtbot, core, 2)
    assert _ids(w) == ['1 (v1)', '2 (v1)', '3 (v1)']
    w.select_comment(2)
    assert w.comment_view_label.text() == 'Made on v1; this is v2. Made on section · cell 1,2,1 PERMX'
    assert w.open_comment_rev_btn.isVisible() and w.open_comment_rev_btn.text() == 'Open v1'
    w.show_comment_btn.click()
    assert core.views()[-1] == {'fig': 'section', 'version_id': 2, 'kw': 'PORO', 'along': 'y', 'cell': [1, 2],
                                'log': False}
    notice = w.selection_notice.text()
    assert notice.startswith("Comment #2's view not fully shown (Made on v1; this is v2)")
    assert 'PERMX is not in this revision (PORO)' in notice
    assert w._active_anchor == {'cell': [1, 2, 1], 'kw': 'PERMX'}       # Core's anchor, as stored
    w.select_comment(1)
    w.show_comment_btn.click()
    assert core.views()[-1]['kw'] == 'PORO' and core.views()[-1]['layer'] == 2
    assert w.selection_notice.text() == 'Made on v1; this is v2: comment #1 is shown on this revision\'s data.'
    pins = [t for t in w.canvas._figure['data'] if (t.get('meta') or {}).get('role') == 'pins']
    assert pins == []                                                   # Core pins only on v1


def test_a_cell_outside_this_revisions_grid_is_not_pinned(qtbot, core):
    w = _workbench(qtbot, core, 2)
    c = dict(w._comment_by_id(1), anchor={'cell': [2, 2, 3], 'kw': 'PORO'})
    w.show_comment_on_view(c)
    assert w._active_anchor is None
    assert "cell (2, 2, 3) is outside the grid of this revision (2 x 2 x 2); not pinned" in w.selection_notice.text()


def test_open_its_revision_loads_it_and_shows_the_comment_there(qtbot, core):
    w = _workbench(qtbot, core, 2)
    w.select_comment(2)
    w.open_comment_rev_btn.click()
    assert w._version_id == 1 and w.selected_model_version()['version_id'] == 1
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PERMX', 'along': 'y', 'cell': [1, 2],
                                'log': False}
    assert w._selected_comment()['id'] == 2 and not w.selection_notice.isVisible()
    assert w._active_anchor == {'cell': [1, 2, 1], 'kw': 'PERMX'}
    assert not w.open_comment_rev_btn.isVisible() and _ids(w) == ['1', '2', '3']

    w.set_model_versions([VERSIONS[1]])                                 # v1 no longer listed in Studio
    w.select_comment(1)
    w._version_id = 2
    w._describe_comment_view(w._selected_comment())
    w.open_comment_revision()
    assert "v1 is not in Studio's model list" in w.selection_notice.text()


def test_posting_after_showing_a_comment_keeps_the_review_safeguards(qtbot, core):
    w = _workbench(qtbot, core, 1)
    w.select_comment(1)
    w.show_comment_btn.click()
    w.comment_input.setText('Agree: inactive by design')
    w.post_comment_btn.click()
    assert core.posted[-1]['anchor'] == {'cell': [2, 2, 2], 'kw': 'PORO'}
    assert core.posted[-1]['view'] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'PORO', 'layer': 2, 'log': False}
    assert core.posted[-1]['version_id'] == 1
    assert not w.approve_btn.isEnabled()                    # approval still needs Core's decision and the name


@pytest.mark.real_core
def test_live_core_comment_and_pin_navigation(qtbot, tmp_path):
    """Comments posted through Core's live ReviewApp, then opened from Studio and found again by their pin."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('record_geo_comment_fixture', TOOLS / 'record_geo_comment_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, (v1, v2) = rec.build(tmp_path)
    app = ReviewApp(cfg, v1, token='T')
    ids = rec.post_comments(app, v1)
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v1)
        w.select_comment(ids[0])
        w.show_comment_btn.click()
        assert w._current_spec['fig'] == 'layer_map' and w._current_spec['layer'] == 2
        assert w._active_anchor == {'cell': [2, 2, 2], 'kw': 'PORO'}
        w.select_comment(ids[2])
        w._on_canvas_clicked('pins', {'x': 2.0, 'y': 2.0, 'text': f'#{ids[0]}'})
        assert w._selected_comment()['id'] == ids[0]
        w._reset_session_view()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v2)
        w.select_comment(ids[1])
        w.show_comment_btn.click()
        assert w._current_spec == {'fig': 'section', 'version_id': v2, 'kw': 'PORO', 'along': 'y', 'cell': [1, 2],
                                   'log': False}
        assert 'PERMX is not in this revision' in w.selection_notice.text()
    finally:
        srv.shutdown()
        srv.server_close()
        app.con.close()
