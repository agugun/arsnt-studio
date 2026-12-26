"""The QC findings table with Core's observed value, limits and evidence (M0D.13, #194; agugun/arsnt#529, GT05 of
#98).

Core's own answers (tools/record_geo_findings_fields_fixture.py, Core 3b98c24), recorded by driving this workbench
against Core's live ReviewApp:
  imported  #139's synthetic 3x2x2 grid: porosity, permeability and kv/kh warns, passing and "n/a" findings
  built     #162's model built from Core's synthetic tops and logs: the tops misfit, NTG's range
Studio shows Core's fields as Core sends them: it compares nothing and derives no status.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest

from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-findings-fields.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'
PORO = 'properties: Porosity within 0-0.4'
TOPS = 'surfaces: Surfaces honour the well tops'


def _replay(model, strip=False):
    r = Replay(FIXTURE)
    r.calls = [c for c in r.calls if c['model'] == model]
    if strip:                                             # a report written before agugun/arsnt#529
        for c in r.calls:
            if c['path'].startswith('/api/meta'):
                c['response'] = copy.deepcopy(c['response'])
                c['response']['findings'] = [{k: v for k, v in f.items() if k not in ('observed', 'limits', 'evidence')}
                                             for f in c['response']['findings']]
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


def _workbench(qtbot, core, vid=1):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1300, 860)
    w.show()
    w.set_active(True)
    w.attach_client(core.client, vid)
    return w


def _heads(w):
    return [w.findings_table.horizontalHeaderItem(c).text() for c in range(w.findings_table.columnCount())]


def _row(w, key):
    for r in range(w.findings_table.rowCount()):
        if f'{w.findings_table.item(r, 0).text()}: {w.findings_table.item(r, 1).text()}' == key:
            return r
    raise AssertionError(f'no finding {key}')


def _cells(w, key):
    r = _row(w, key)
    return [w.findings_table.item(r, c) for c in range(w.findings_table.columnCount())]


def test_observed_and_limits_are_cores(qtbot, imported):
    w = _workbench(qtbot, imported)
    assert _heads(w) == ['Area', 'Check', 'Status', 'Observed', 'Limits', 'Detail']
    area, check, status, observed, limits, detail = _cells(w, PORO)
    assert (status.text(), observed.text(), limits.text()) == ('warn', '0.45', 'warn above 0.4')
    assert observed.toolTip() == 'largest PORO of an active cell'
    assert limits.toolTip() == 'geo_import_qc_lib.PORO_HIGH: porosity above this is unusual for reservoir rock'
    assert detail.text().startswith('1 active cells above 0.4')            # unchanged, last
    k = _cells(w, 'properties: Permeability up to 20,000 mD')
    assert (k[3].text(), k[4].text()) == ('25,000 mD', 'warn above 20,000 mD')
    thin = _cells(w, 'grid: No collapsed active cells')
    assert (thin[2].text(), thin[3].text(), thin[4].text()) == ('pass', '10 m', 'warn below 0.01 m')
    assert _cells(w, 'grid: Active cells')[4].text() == 'fail at or below 0'
    assert w.qc_rollup.text() == '9 pass · 4 warn · 0 fail'                   # the rollup, as before


def test_two_limits_and_a_range_on_a_built_model(qtbot, built):
    w = _workbench(qtbot, built)
    tops = _cells(w, TOPS)
    assert tops[4].text() == 'warn above 2 m; fail above 10 m' and tops[3].text().endswith(' m')
    assert tops[4].toolTip() == ('geo_qc_lib.TOP_WARN, geo_qc_lib.TOP_FAIL: surface vs well top at the well\'s '
                                 'column')
    ntg = _cells(w, 'properties: NTG within 0-1')
    assert ntg[3].text() == '0.602268 – 1' and ntg[4].text() == 'fail below 0; fail above 1'
    assert ntg[3].toolTip() == 'NTG of the cells'
    hc = _cells(w, 'volumes: Hydrocarbon pore volume')
    assert hc[3].text().endswith(' rm3') and hc[4].text() == 'fail at or below 0 rm3'


def test_findings_without_the_fields_stay_blank(qtbot, imported, built):
    w = _workbench(qtbot, imported)
    for key in ('properties: Net to gross', 'grid: Grid orientation', 'grid: Cell sizes', 'faults: Faults'):
        c = _cells(w, key)
        assert (c[3].text(), c[4].text()) == ('', '')
        assert c[3].toolTip() == c[4].toolTip() == w.NOT_RECORDED
    w2 = _workbench(qtbot, built)
    c = _cells(w2, 'properties: PERMY = PERMX')                           # np.allclose: Core records none
    assert (c[3].text(), c[4].text()) == ('', '')


def test_an_older_report_has_blanks_and_the_table_works_as_before(qtbot):
    old = _replay('imported', strip=True)
    try:
        w = _workbench(qtbot, old)
        c = _cells(w, PORO)
        assert (c[2].text(), c[3].text(), c[4].text()) == ('warn', '', '') and c[3].toolTip() == w.NOT_RECORDED
        assert c[5].text().startswith('1 active cells above 0.4')
        w._on_finding_clicked(_row(w, PORO), 0)                           # #139: still locates its cells
        assert w._active_anchor == {'finding': PORO} and 'observed' not in w._pinned['finding']
    finally:
        old.close()


def test_the_status_colour_and_the_pinned_finding(qtbot, imported):
    w = _workbench(qtbot, imported)
    from PySide6.QtCore import Qt
    from arsnt_studio.theme import status_colors
    r = _row(w, PORO)
    colors = status_colors('warn', w._theme)                                      # the theme's own rule, as before
    status = w.findings_table.item(r, 2)
    assert status.background().style() == (Qt.NoBrush if colors is None else Qt.SolidPattern)
    for c in (3, 4):                                                              # the new cells take no status colour
        assert w.findings_table.item(r, c).background().style() == Qt.NoBrush
    w._on_finding_clicked(r, 0)
    p = w._pinned['finding']
    assert p['observed'] == {'unit': None, 'value': 0.45, 'what': 'largest PORO of an active cell'}
    assert p['limits'] == [{'status': 'warn', 'unit': None, 'value': 0.4, 'when': 'above'}]
    assert p['evidence']['source'] == 'geo_import_qc_lib.PORO_HIGH'


@pytest.mark.real_core
def test_live_core_findings_fields(qtbot, tmp_path):
    """Core's live ReviewApp on #139's synthetic grid: the porosity warn's observed value and limit."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_findings_fields_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, vid = rec.build(tmp_path)['imported']
    app = ReviewApp(cfg, vid, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), vid)
        c = _cells(w, PORO)
        assert (c[3].text(), c[4].text()) == ('0.45', 'warn above 0.4')
    finally:
        srv.shutdown()
        app.con.close()
