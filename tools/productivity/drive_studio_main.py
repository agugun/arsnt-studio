"""Reach each screen the SPE1 protocol uses in Studio main, offscreen (#290, the after count of #285). Records a
decision never: decision dialogs are read and closed, the QC page's decision submit is replaced by a recorder, and only builds
and runs answer Yes.

    QT_QPA_PLATFORM=offscreen python tools/productivity/drive_studio_main.py <arsnt.toml> <study> <screenshot dir> \
        build:<task>,evidence:<component>,review:<kind>,reviewqc:<kind>,...

Run it from a Studio checkout's environment, with the matching Core's `arsnt` first on PATH. The steps run in the
order given:
- build: on the Workflow page, select the task, click its Build or Run action, answer Yes;
- evidence: on Readiness, the row, Show evidence, then Load QC & Visualization for a model;
- review: on Reviews, the row's decision dialog, read and closed;
- reviewqc: on Reviews, the row's Open QC & Visualization, then Load fluid QA/QC for fluid.
"""
import sys
import time

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QDialog, QLineEdit
app = QApplication([])
from arsnt_studio.app import Studio
from arsnt_studio import workbench as wbmod

def pump(ms=300):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents(QEventLoop.AllEvents, 50)

config, study, out = sys.argv[1:4]
steps = sys.argv[4].split(',')
asked, shown, submitted = [], [], []
QMessageBox.question = staticmethod(lambda *a, **k: asked.append(a[1]) or QMessageBox.Yes)
def read_dialog(self):
    shown.append({'title': self.windowTitle(), 'buttons': [b.text() for b in self.findChildren(QPushButton)],
                  'fields': [e.placeholderText() for e in self.findChildren(QLineEdit)]})
    return QDialog.Rejected
QDialog.exec = read_dialog
wbmod.NativeQCWorkbench._submit_decision = lambda self, action: submitted.append(action)
w = Studio(config); w.resize(1500, 950); w.show(); pump(1500); w.refresh(); pump(1500)
names = [w.selector.itemText(i) for i in range(w.selector.count())]
w.selector.setCurrentIndex(names.index(study)); pump(2500)
print('page on open:', w.tabs.tabText(w.tabs.currentIndex()))

def build(kind):
    w.tabs.setCurrentWidget(w.workflow_page); pump(500)
    t = w.workflow
    for r in range(t.rowCount()):
        if t.item(r, 0).text() == kind:
            t.selectRow(r)
    pump(500)
    b = next((b for b in w.workflow_action_buttons if b.text().startswith(('Build', 'Run Simulation'))), None)
    print(kind, 'workflow buttons:', [b.text() for b in w.workflow_action_buttons])
    if b is None:
        return
    asked.clear(); b.click(); pump(500)
    for _ in range(1200):
        pump(500)
        if w.process is None:
            break
    print(kind, 'asked:', asked, '| result:', w.info_view.toPlainText()[-260:].replace(chr(10), ' '))
    w.refresh(); pump(3000)

def evidence(comp):
    w.tabs.setCurrentWidget(w.readiness_page); pump(4000)
    p = w.readiness_page
    print(comp, 'readiness:', [(p.tree.topLevelItem(i).text(0), p.tree.topLevelItem(i).text(1),
                                p.tree.topLevelItem(i).text(5)) for i in range(p.tree.topLevelItemCount())])
    p.select_component(comp); pump(300)
    print(comp, 'next action:', (p.selected_row() or {}).get('next_action'))
    p.evidence_btn.click(); pump(15000)
    wb0 = w.workbench_page
    if comp in ('geo', 'res', 'well') and w.tabs.currentWidget() is wb0 and hasattr(wb0, 'open_btn'):
        wb0.open_btn.click(); pump(25000)
        print(comp, 'after Load QC:', wb0.status_label.text()[:160] if hasattr(wb0, 'status_label') else '')
    page = w.tabs.currentWidget()
    print(comp, 'evidence page:', w.tabs.tabText(w.tabs.currentIndex()))
    wb = w.workbench_page
    vc = getattr(wb, 'view_combo', None)
    if vc is not None:
        print(comp, 'views:', [vc.itemText(i) for i in range(vc.count())])
    for name in ('confirm_input', 'approve_btn'):
        o = getattr(wb, name, None)
        if o is not None:
            print(comp, name, 'visible', o.isVisible(), 'enabled', o.isEnabled(),
                  getattr(o, 'placeholderText', lambda: o.text())())
    w.grab().save(f'{out}/after-{comp}.png')

def reviews_dialog(kind_word):
    w.tabs.setCurrentWidget(w.reviews_page); pump(1500)
    t = w.pending_reviews
    for r in range(t.rowCount()):
        cells = [t.item(r, c).text() if t.item(r, c) else '' for c in range(t.columnCount())]
        if kind_word in ' '.join(cells):
            t.selectRow(r); pump(400)
            shown.clear(); w.open_decision_dialog(reject=False); pump(300)
            print(kind_word, 'reviews row:', cells[:4], '| dialog:', shown)

for k in steps:
    if k.startswith('build:'):
        build(k[6:])
    elif k.startswith('evidence:'):
        evidence(k[9:])
    elif k.startswith('reviewqc:'):
        kw = k[9:]
        w.tabs.setCurrentWidget(w.reviews_page); pump(1500)
        t = w.pending_reviews
        for r in range(t.rowCount()):
            cells = [t.item(r, c).text() if t.item(r, c) else '' for c in range(t.columnCount())]
            if kw in ' '.join(cells):
                t.selectRow(r); pump(400)
                w.open_workbench_btn.click(); pump(25000)
                wb = w.workbench_page
                print(kw, 'reviews->QC:', w.tabs.tabText(w.tabs.currentIndex()), '|', wb.status_label.text()[:160])
                vc = wb.view_combo
                print(kw, 'views:', [vc.itemText(i) for i in range(vc.count())], '| confirm:',
                      wb.confirm_input.isEnabled(), wb.confirm_input.placeholderText())
                if kw == 'fluid':
                    wb.stored_fluid_btn.click(); pump(8000)
                    print(kw, 'after Load fluid QA/QC:', w.tabs.tabText(w.tabs.currentIndex()), '| confirm visible',
                          wb.confirm_input.isVisible(), 'enabled', wb.confirm_input.isEnabled(),
                          wb.confirm_input.placeholderText(), '| approve visible', wb.approve_btn.isVisible())
                w.grab().save(f'{out}/after-reviewqc-{kw}.png')
    elif k.startswith('review:'):
        reviews_dialog(k[7:])
print('submitted decisions:', submitted)
w.close()
