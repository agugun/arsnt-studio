"""#333: a row of export buttons made every QC page 1,690 px wide, where the default window leaves it 1,064."""
from __future__ import annotations

from arsnt_studio.export_menu import ExportMenuButton
from arsnt_studio.init_view import NativeInitQCView
from arsnt_studio.sim_view import NativeSimQCView
from arsnt_studio.workbench import NativeQCWorkbench

ROOM = 1064          # the QC page's width in the default 1380 x 840 window


def test_every_qc_page_fits_the_default_window(qtbot):
    page = NativeQCWorkbench()
    qtbot.addWidget(page)
    stack = page.session_stack
    wide = {type(stack.widget(i)).__name__: stack.widget(i).minimumSizeHint().width() for i in range(stack.count())}
    assert len(wide) == 6 and not {k: v for k, v in wide.items() if v > ROOM}


def test_the_menu_is_available_when_one_of_its_exports_is_and_runs_it(qtbot):
    button, ran = ExportMenuButton(), []
    qtbot.addWidget(button)
    a, b = button.add('A…', 'about A', lambda: ran.append('a')), button.add('B…', 'about B', lambda: ran.append('b'))
    assert not button.isEnabled() and not a.isEnabled() and a.toolTip() == 'about A'
    b.setEnabled(True)
    assert button.isEnabled()
    a.trigger()
    b.trigger()
    assert ran == ['b']                # an unavailable export does nothing
    b.setEnabled(False)
    assert not button.isEnabled()


def test_both_pages_keep_all_their_exports(qtbot):
    sim, init = NativeSimQCView(), NativeInitQCView()
    qtbot.addWidget(sim)
    qtbot.addWidget(init)
    assert [x.text() for x in sim.export_menu_btn.exports.actions()] == [
        'Export CSV…', 'Export Numerical CSV…', 'Export Checks CSV…', 'Export Material Balance CSV…',
        'Export Controls CSV…', 'Export History CSV…']
    assert [x.text() for x in init.export_menu_btn.exports.actions()] == [
        'Export FIP CSV…', 'Export Components CSV…', 'Export FIP Closure CSV…', 'Export Checks CSV…',
        'Export Cells vs Flow CSV…', 'Export Depth Bins CSV…', 'Export Region References CSV…', 'Export Coverage CSV…',
        'Export Connections CSV…']
    assert not sim.export_menu_btn.isEnabled() and not init.export_menu_btn.isEnabled()
