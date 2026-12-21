"""Captured pressure inventory on actual pinned Core v1 recordings."""
import gzip
from pathlib import Path

from arsnt_studio import fluid_data as fd, fluid_lab_data as ld, fluid_lab_pressure as lp
from arsnt_studio.fluid_view import FluidStoredView

FIXTURES = Path(__file__).parent / 'fixtures'
CCE, BO, RS, DENSITY, VISCOSITY = ld.PROPERTIES


def data(name='captured'):
    with gzip.open(FIXTURES / f'fluid-lab-v1-{name}.json.gz', 'rt') as f:
        return fd.parse_dataset(f.read(), 0, 1)


def test_pressure_only_rows_use_actual_coordinates_and_property_specific_counts():
    series = ld.validate(data()['laboratory_matching'], 1)
    rows = lp.inventory(series[CCE])
    groups = lp.summary(rows)
    assert groups == [('Lab paired', 1, 1, 0, 100.0001, 100.0001, lp.UNIT),
                      ('Lab excluded', 4, 4, 0, 200., 500., lp.UNIT),
                      ('EOS observations', 5, 5, 0, 100.0002, 600., lp.UNIT)]
    figure = lp.figure(rows)
    assert figure['data'][0]['x'] == [100.0001]
    assert figure['data'][1]['x'] == [200., 300., 400., 500.]
    assert figure['data'][2]['x'] == [100.0002, 200., 200.0001, 400., 600.]
    assert all(t['mode'] == 'markers' for t in figure['data'])
    assert rows[3]['observation']['value']['kind'] == 'text'
    assert lp.source_values(rows[3])[1] == '/lab/cce/3'
    assert lp.inventory(series[BO])[0]['observation']['pointer'] == lp.inventory(series[RS])[0]['observation']['pointer']
    assert all(len(lp.inventory(series[rid])) == 6 for rid in (BO, RS, DENSITY))


def test_invalid_pressure_preserved_but_not_plotted():
    series = ld.validate(data()['laboratory_matching'], 1)
    rows = lp.inventory(series[VISCOSITY])
    assert lp.summary(rows)[2][1:4] == (2, 1, 1)
    assert rows[1]['observation']['pressure_bar'] is None
    assert lp.figure(rows, 1)['data'][-1]['name'] != 'Selected source'
    assert lp.figure(rows, 2)['data'][-1]['customdata'] == [2]


def test_native_pressure_inventory_selection_and_separate_stored_units(qtbot, monkeypatch):
    v = FluidStoredView()
    qtbot.addWidget(v)
    v.resize(1450, 1000)
    v.show()
    v._show(data())
    r = v.readiness_view
    a = r.lab_pressure
    v.tabs.setCurrentWidget(r)
    r.pages.setCurrentWidget(a)
    assert 'stored FIELD' in a.context.text()
    assert a._figure['layout']['xaxis']['title']['text'] == 'Pressure (bar absolute)'
    assert r._figure['layout']['xaxis']['title']['text'] == 'Stored pressure (psia)'
    assert a.sources.rowCount() == 10 and a.summary.rowCount() == 3
    a._point_clicked('lab_pressure_point', {'curveNumber': 1, 'pointNumber': 2})
    assert a.source_table.selectionModel().selectedRows()[0].row() == 3
    assert '/lab/cce/3' in a.detail.toPlainText() and 'invalid' in a.detail.toPlainText()
    assert a._figure['data'][-1]['x'] == [400.]
    a.property_combo.setCurrentIndex(a.property_combo.findData(VISCOSITY))
    a.source_table.selectRow(1)
    assert a.sources.rowCount() == 3 and '/model/viscosity/0' in a.detail.toPlainText()
    assert a._figure['data'][-1]['name'] != 'Selected source'
    calls = []
    monkeypatch.setattr(a.canvas, 'reset_view', lambda: calls.append('lab pressure'))
    v.reset_zoom()
    assert calls == ['lab pressure']
    v.set_theme('dark')
    assert a.canvas._theme == 'dark'
    v.invalidate()
    assert a._figure is None and a.sources.rowCount() == 0 and not a.property_combo.isEnabled()
    assert not a.detail.toPlainText()


def test_refused_malformed_and_wrong_revision_do_not_hide_stored_pressure(qtbot):
    v = FluidStoredView()
    qtbot.addWidget(v)
    a = v.readiness_view.lab_pressure
    v._show(data())
    assert a._figure
    wrong = data()
    wrong['laboratory_matching']['version_id'] = 99
    malformed = data()
    malformed['laboratory_matching']['series'][0]['pairs'][0]['lab']['pointer'] = '/wrong/0'
    for d in (data('refused'), wrong, malformed):
        v._show(d)
        assert not a._figure and a.sources.rowCount() == 0 and not a.property_combo.isEnabled()
        assert v.readiness_view._figure and v.canvas
        assert 'refused' in a.context.text() or 'Invalid laboratory evidence' in a.context.text()
