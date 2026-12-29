"""Reach each Studio 1.2.0 screen the SPE1 protocol uses, offscreen, on a workspace whose fluid and geo versions wait
for review (#285). Records a decision never: the decision dialog's exec is replaced by one that reads its buttons and
closes it, and the external-file question is answered No.

    QT_QPA_PLATFORM=offscreen python tools/productivity/drive_studio_1_2.py <arsnt.toml> <study> <screenshot dir>

Run it from a Studio 1.2.0 checkout's environment, with Core 1.2.1's `arsnt` first on PATH.
"""
import sys
import time

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton

app = QApplication([])
from arsnt_studio.app import Studio  # noqa: E402  (after the QApplication)


def pump(ms=300):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents(QEventLoop.AllEvents, 50)


def cells(table, r):
    return [table.item(r, c).text() if table.item(r, c) else '' for c in range(table.columnCount())]


config, study, out = sys.argv[1:4]
w = Studio(config)
w.resize(1500, 950)
w.show()
pump(1500)
w.refresh()
pump(1500)
names = [w.selector.itemText(i) for i in range(w.selector.count())]
w.selector.setCurrentIndex(names.index(study))
pump(2000)
print('page on open:', w.tabs.tabText(w.tabs.currentIndex()))

asked = []
QMessageBox.question = staticmethod(lambda *a, **k: asked.append(a[1]) or QMessageBox.No)
w.tabs.setCurrentWidget(w.artifact_page)
pump(500)
t = w.artifact_table
for r in range(t.rowCount()):
    print('artifact:', cells(t, r)[:2])
    if cells(t, r)[1].startswith('fluid'):
        t.selectRow(r)
        pump(200)
        w.open_artifact.click()
        pump(300)
print('opening the fluid report asks:', asked)

shown = {}


def read_dialog(self):
    shown['title'] = self.windowTitle()
    shown['buttons'] = [b.text() for b in self.findChildren(QPushButton)]
    return 0                                     # closed: nothing confirmed


QDialog.exec = read_dialog
w.tabs.setCurrentWidget(w.reviews_page)
pump(800)
t = w.pending_reviews
for r in range(t.rowCount()):
    row = cells(t, r)
    t.selectRow(r)
    pump(400)
    w.open_decision_dialog(reject=False)
    print(row[1], 'decision dialog:', shown)
    w.open_workbench_btn.click()
    pump(20000)
    print(row[1], 'QC page:', w.workbench_page.status_label.text()[:160])
    w.grab().save(f'{out}/studio-1.2.0-qc-{row[1]}.png')
    w.tabs.setCurrentWidget(w.reviews_page)
    pump(500)
w.close()
