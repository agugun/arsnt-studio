"""Probe existing disposable SPE1 studies. No builds, approvals or decision submissions.

QT_QPA_PLATFORM=offscreen python tools/productivity/check_workflow.py CONFIG STUDY fluid geo
Use one or more pending components per study. An ambiguous target is a failed clean-path check.
"""
import argparse
import csv
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from arsnt_studio.app import Studio


def wait(app, predicate, description):
    end = time.monotonic() + 90
    while not predicate():
        if time.monotonic() >= end:
            raise RuntimeError(f'Timed out waiting for {description}')
        app.processEvents(QEventLoop.AllEvents, 100)
        time.sleep(.02)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config')
    parser.add_argument('study')
    parser.add_argument('components', nargs='+', choices=['fluid', 'geo', 'res', 'well', 'deck'])
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[2] / 'docs/productivity/spe1-actions-direct.csv'
    with path.open(encoding='utf-8', newline='') as stream:
        ledger = list(csv.DictReader(stream))
    app = QApplication([])
    # Only navigation is exercised. Cancel any unexpected dialog.
    QDialog.exec = lambda self: QDialog.Rejected
    QMessageBox.question = staticmethod(lambda *a, **kw: QMessageBox.No)
    QMessageBox.warning = staticmethod(lambda *a, **kw: QMessageBox.Ok)
    w = Studio(args.config)
    try:
        w.show()
        wait(app, lambda: w.selector.count() > 0, 'workspace connection')
        w.refresh()
        index = w.selector.findText(args.study)
        if index < 0:
            raise RuntimeError('Study not found')
        w.selector.setCurrentIndex(index)
        for kind in args.components:
            w.tabs.setCurrentWidget(w.workflow_page)
            w.refresh()
            t = w.workflow
            row = next(i for i in range(t.rowCount()) if t.item(i, 0).text() == kind)
            t.selectRow(row)
            options = w._workflow_candidates(kind)
            if len(options) != 1:
                raise RuntimeError(f'{kind}: expected one pending target, found {len(options)}')
            ident = next(iter(options.values()))[0]
            actions = [r['action'] for r in ledger if r['step'] == kind and r['reason'] == 'navigation']
            if actions[:2] != ['click Workflow in the Project Tree', f'select the {kind} row'] or len(actions) != 3:
                raise RuntimeError(f'{kind}: expected one navigation action from the selected task')
            expected = actions[2].removeprefix('click ')
            button = next(b for b in w.workflow_action_buttons if b.text().replace('&&', '&') == expected)
            if not button.isEnabled():
                raise RuntimeError(f'{expected} disabled')
            button.click()
            wb = w.workbench_page
            if w.tabs.currentWidget() is not wb:
                raise RuntimeError(f'{kind}: shortcut did not open QC')
            if kind in ('fluid', 'deck'):
                def ready():
                    identity = wb.stored_decision_identity()
                    return (identity and identity[:3] == (kind, w.connection, ident)
                            and wb.stored_approve_btn.isVisible() and wb.stored_approve_btn.isEnabled())
                wait(app, ready, expected)
                print(kind, ident, expected, wb.stored_approve_btn.text(), flush=True)
            else:
                def live():
                    selected = wb.selected_model_version() or {}
                    return (selected.get('kind') == kind and selected.get('version_id') == ident
                            and wb.confirm_input.isEnabled() and wb.view_combo.count() > 0
                            and wb._version_id == ident and wb._meta and wb._meta.get('kind') == kind)
                wait(app, live, expected)
                views = [wb.view_combo.itemText(i) for i in range(wb.view_combo.count())]
                looks = [r['action'].removeprefix('look at view ') for r in ledger
                         if r['step'] == kind and r['reason'] == 'look']
                if set(looks) != set(views):
                    raise RuntimeError(f'{kind}: check ledger against {views}')
                print(kind, ident, expected, views, flush=True)
    finally:
        w.close()


if __name__ == '__main__':
    main()
