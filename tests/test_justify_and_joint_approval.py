"""#318: justify material warnings, and approve several model versions together."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QMessageBox, QPushButton

from arsnt_studio import joint_approval as ja
from arsnt_studio import review_decision as rd
from arsnt_studio import warning_justifications as wj
from arsnt_studio.app import Studio
from arsnt_studio.backend import Connection
from tests.test_backend import core_contract, fake_core
from tests.test_review_decision import (FakeCore, core, db, drive_dialog, load, select_pending,  # noqa: F401
                                        smallest, window)

A, B, C = 'a' * 64, 'b' * 64, 'c' * 64


def finding(fid=A, cls='material', text='PERMX has zero values', status='warn', where=None):
    return {'finding': fid, 'source': 'validator', 'status': status, 'rule': 'r', 'class': cls, 'text': text,
            'where': where, 'needs_justification': cls == 'material'}


FOUND = [finding(B, 'advisory', 'mean porosity'), finding(C, 'mandatory', 'NTG within 0-1', 'fail'),
         finding(A, where='SWOF satnum 1')]


def contract_of(ws, *, joint=True, justify=True):
    with sqlite3.connect(ws.database) as con:
        schema = con.execute('PRAGMA user_version').fetchone()[0]
    c = core_contract(ws, 'contract-1-schema-29.json', schema=schema)
    if not justify:                    # an older Core: before warnings needed a justification, or joint approval
        c['commands']['review readiness']['json'].remove('qc_findings')
        for command in ('review approve', 'review approve-together'):
            c['commands'][command]['args'] = c['commands'][command]['args'].replace(' [--justify FINDING TEXT]...', '')
    if not joint:
        del c['commands']['review approve-together']
    return c


# ---------------------------------------------------------------- the form
def test_core_says_what_needs_a_justification(qtbot):
    form = wj.JustificationForm()
    qtbot.addWidget(form)
    assert form.complete() and form.justifications() == {}         # an older Core lists nothing
    form.show_findings(FOUND)
    assert list(form.fields) == [A] and not form.complete()
    form.fields[A].setText('   ')
    assert not form.complete()
    form.fields[A].setText(' sealing layer ')
    assert form.complete() and form.justifications() == {A: 'sealing layer'}
    form.show_findings([*FOUND, finding(B[:-1] + 'd')])            # another finding: what was typed stays
    assert form.fields[A].text() == ' sealing layer ' and not form.complete()
    form.show_findings([finding('e' * 64)])                        # a resubmission: other ids, empty fields
    assert form.justifications() == {}


@pytest.mark.parametrize('rows', [None, {}, ['x'], [{**finding(), 'needs_justification': 1}],
                                  [{**finding(), 'finding': ''}], [{'finding': A}]])
def test_findings_out_of_form_are_refused(rows):
    with pytest.raises(ValueError):
        wj.parse(rows)


def test_the_modelers_text_is_not_markup(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel
    form = wj.JustificationForm()
    qtbot.addWidget(form)
    form.show_findings([finding(text='<b>all fine</b>')])
    label, = form.widget().findChildren(QLabel)
    assert label.textFormat() == Qt.PlainText and '<b>' in label.text()


# ---------------------------------------------------------------- the commands
def test_the_commands_carry_them(workspace, monkeypatch):
    from arsnt_studio.backend import StudyReader
    reader = StudyReader(Connection.load(workspace.config))
    fake_core(monkeypatch, contract_of(workspace))
    shown = {'qc_report': 1, 'submitted': '2026-12-15 10:00:00'}
    _, args = reader.review_decision_command('Model QC', 'geo', 5, 'approve', shown=shown,
                                             justifications={A: 'sealing', B: '-2 m is fine'})
    assert args[-6:] == ['--justify', A, 'sealing', '--justify', B, ' -2 m is fine']
    _, args = reader.approve_together_command([('geo', 5, 1, 't1'), ('well', 6, 2, 't2')], comment=' ok ',
                                              justifications={A: 'sealing'})
    assert args[2:] == ['review', 'approve-together', '--model', 'geo', '5', '1', 't1', '--model', 'well', '6', '2',
                        't2', '--comment', 'ok', '--justify', A, 'sealing']


def test_the_commands_refuse_what_core_would_misread(workspace, monkeypatch):
    from arsnt_studio.backend import StudyReader
    reader = StudyReader(Connection.load(workspace.config))
    con = reader.connection
    for versions in ([('geo', 5, 1, 't')], [('geo', 5, 1, 't'), ('well', 6, None, 't')],
                     [('geo', 5, 1, 't'), ('well', 6, 2, None)], [('geo', 5, 1, 't'), ('deck', 6, 2, 't')]):
        with pytest.raises(ValueError):
            con.approve_together_args(versions)
    for bad in ({A: ' '}, {'--comment': 'x'}):
        with pytest.raises(ValueError):
            con.review_decision_args('Model QC', 'geo', 5, 'approve', justifications=bad)
    with pytest.raises(ValueError):
        con.review_decision_args('Model QC', 'geo', 5, 'reject', comment='no', justifications={A: 'x'})
    fake_core(monkeypatch, contract_of(workspace, joint=False, justify=False))         # an older Core
    with pytest.raises(ValueError, match='one version at a time'):
        reader.approve_together_command([('geo', 5, 1, 't'), ('well', 6, 2, 't')])
    with pytest.raises(ValueError, match='takes no justification'):
        reader.review_decision_command('Model QC', 'geo', 5, 'approve', justifications={A: 'x'})


# ---------------------------------------------------------------- the Reviews page
def readiness_gives(window, monkeypatch, rows, message='Guards passed.', declares=True):
    def read(target):
        window.reader.contract = contract_of(window.ws, justify=declares)
        return {'qc_findings': rows, 'legacy_review': {'message': message}}
    monkeypatch.setattr(window.reader, 'read_review_readiness', read)


def in_dialog(act):
    """Run act(dialog) in the next modal dialog, then close it."""
    def go():
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QDialog):
            return QTimer.singleShot(20, go)
        try:
            act(dialog)
        finally:                    # a failed check never leaves the dialog waiting
            if dialog.isVisible():
                dialog.reject()
    QTimer.singleShot(20, go)


def button(dialog, text):
    return next(b for b in dialog.findChildren(QPushButton) if b.text().startswith(text))


def confirming(calls, name, monkeypatch, window):
    def command(*args, **kw):
        calls.append((args, kw))
        return sys.executable, ['-c', "assert input(\"Type 'approve' to confirm: \").strip() == 'approve'"]
    monkeypatch.setattr(window.reader, name, command)


def test_approving_waits_for_each_justification(window, monkeypatch):
    calls = []
    confirming(calls, 'review_decision_command', monkeypatch, window)
    readiness_gives(window, monkeypatch, FOUND)
    select_pending(window, 102)

    def act(dialog):
        form = dialog.findChild(wj.JustificationForm)
        next(e for e in dialog.findChildren(QLineEdit) if 'to confirm' in e.placeholderText()).setText('approve')
        assert not button(dialog, 'Confirm').isEnabled() and not button(dialog, 'Copy').isEnabled()
        form.fields[A].setText('sealing layer')
        assert button(dialog, 'Copy').isEnabled()
        button(dialog, 'Confirm').click()
    in_dialog(act)
    window.open_decision_dialog(reject=False)
    assert calls[0][1]['justifications'] == {A: 'sealing layer'}
    assert calls[0][1]['shown'] == {'qc_report': 1, 'submitted': '2026-12-15 10:00:00.000000'}


@pytest.mark.parametrize('rows, declares, said', [
    (None, True, "QC findings have changed"), ([{'finding': 1}], True, 'out of form'), (FOUND, False, '')])
def test_unread_findings_are_said_and_an_older_core_is_as_before(window, monkeypatch, rows, declares, said):
    readiness_gives(window, monkeypatch, rows, 'its QC findings have changed.', declares)
    select_pending(window, 102)
    found, why = window._core_findings(window.review_eligibility())
    assert found == [] and (said in why if said else why == '')


def test_rejecting_asks_for_none(qtbot, window, monkeypatch):
    calls = []

    def command(*args, **kw):
        calls.append(kw)
        return sys.executable, ['-c', "input(\"Type 'reject' to confirm: \")"]
    monkeypatch.setattr(window.reader, 'review_decision_command', command)
    monkeypatch.setattr(window.reader, 'read_review_readiness', lambda *_: pytest.fail('not needed to reject'))
    select_pending(window, 102)
    assert drive_dialog(qtbot, window, reject=True, word='reject')['enabled']
    assert calls and 'justifications' not in calls[0]


# ---------------------------------------------------------------- several together
def pair(window):
    """A second waiting version beside fluid 102: another fluid model of the study."""
    select_pending(window, 102)
    s = window.current
    row = dict(next(m for m in s['reviews']['model_versions'] if m['version_id'] == 102 and m['kind'] == 'fluid'),
               kind='geo', version_id=55, model_name='G', version=1)
    s['reviews']['model_versions'].append(row)
    s['reviews']['pending_models'].append(row)
    window.update_review_actions()
    return window._joint_candidates()


def test_two_waiting_versions_are_needed(window):
    select_pending(window, 102)
    assert not window.approve_together_btn.isEnabled()
    assert [e.target[1:] for e in pair(window)] == [('fluid', 102), ('geo', 55)]
    assert window.approve_together_btn.isEnabled()
    window.current['reviews']['feedback'].append({'id': 9, 'model_kind': 'geo', 'version_id': 55, 'status': 'open',
                                                  'severity': 'change', 'comment': 'x'})
    window.update_review_actions()
    assert not window.approve_together_btn.isEnabled()         # a blocked one isn't offered


def test_the_review_page_still_fits_a_small_window(qtbot, window):
    select_pending(window, 102)
    smallest(qtbot, window)


def test_the_joint_dialog_asks_for_every_chosen_ones(qtbot, window):
    rows = {'fluid': [], 'geo': FOUND}
    dialog = ja.JointApprovalDialog(pair(window), lambda e: (rows[e.target[1]], 'unread' * (e.target[1] == 'fluid')))
    qtbot.addWidget(dialog)
    dialog.boxes[0].setChecked(True)
    dialog.confirm.setText('approve')
    assert not dialog.run_btn.isEnabled()                      # one is not together
    dialog.boxes[1].setChecked(True)
    assert dialog.confirm.text() == ''                         # typed for another choice
    dialog.confirm.setText('approve')
    assert not dialog.run_btn.isEnabled()
    dialog.forms[1].fields[A].setText('sealing')
    assert dialog.run_btn.isEnabled() and dialog.justifications() == {A: 'sealing'}
    dialog.boxes[1].setChecked(False)
    assert dialog.justifications() == {} and not dialog.run_btn.isEnabled()


def test_together_binds_to_what_was_shown(window, monkeypatch):
    calls = []
    confirming(calls, 'approve_together_command', monkeypatch, window)
    monkeypatch.setattr(window, '_recheck_decision', lambda target, action, before: None)
    versions = pair(window)
    assert window.execute_joint_approval(versions, comment='ok', justifications={A: 'sealing'}) is True
    (given,), kw = calls[0]
    assert given == [('fluid', 102, 1, '2026-12-15 10:00:00.000000'), ('geo', 55, 1, '2026-12-15 10:00:00.000000')]
    assert kw == {'comment': 'ok', 'justifications': {A: 'sealing'}}


def test_one_that_changed_stops_them_all(window, monkeypatch):
    calls, versions = [], None
    confirming(calls, 'approve_together_command', monkeypatch, window)
    versions = pair(window)                                    # geo 55 isn't in the database: gone at the recheck
    assert window.execute_joint_approval(versions) is None and calls == []


# ---------------------------------------------------------------- the workbench panel
def with_findings(core, rows, error=None):
    meta = type(core).meta

    def more(self=core):
        m = meta(core)
        m['decision'].update(findings=rows, findings_error=error)
        return m
    core.meta = more


def test_the_workbench_sends_them(window, core):  # noqa: F811
    with_findings(core, FOUND)
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    assert not wb.approve_btn.isEnabled()
    wb.justify_form.fields[A].setText('sealing')
    assert wb.approve_btn.isEnabled()
    wb._submit_decision('approve')
    assert core.decisions[0]['justifications'] == {A: 'sealing'}


def test_the_workbench_rejects_without_them(window, core):  # noqa: F811
    with_findings(core, FOUND)
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.decision_comment.setText('wrong contacts')
    assert wb.reject_btn.isEnabled() and not wb.approve_btn.isEnabled()
    wb._submit_decision('reject')
    assert 'justifications' not in core.decisions[0]


@pytest.mark.parametrize('rows, error', [([], 'QC findings are gone'), ([{'finding': A}], None)])
def test_the_workbench_locks_approval_on_unread_findings(window, core, rows, error):  # noqa: F811
    with_findings(core, rows, error)
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    assert not wb.approve_btn.isEnabled() and (error or 'out of form') in wb.board_label.text()


# ---------------------------------------------------------------- what blocks (#320)
BLOCKING = {**finding(C, 'mandatory', 'NTG within 0-1', 'fail'), 'blocks_approval': True}


def test_only_core_says_what_blocks(qtbot):
    form = wj.JustificationForm()
    qtbot.addWidget(form)
    form.show_findings([finding(C, 'mandatory', 'NTG', 'fail')])         # an older Core doesn't block on it
    assert form.complete()
    form.show_findings([finding(), BLOCKING])
    form.fields[A].setText('sealing')
    assert form.blocked() and not form.complete()
    with pytest.raises(ValueError):
        wj.parse([{**finding(), 'blocks_approval': 'yes'}])


def test_a_blocking_finding_locks_the_dialog(window, monkeypatch):
    readiness_gives(window, monkeypatch, [BLOCKING])
    select_pending(window, 102)
    seen = []

    def act(dialog):
        next(e for e in dialog.findChildren(QLineEdit) if 'to confirm' in e.placeholderText()).setText('approve')
        seen.extend(button(dialog, b).isEnabled() for b in ('Confirm', 'Copy'))
    in_dialog(act)
    window.open_decision_dialog(reject=False)
    assert seen == [False, False]


def test_a_blocking_finding_locks_approving_together(qtbot, window):
    dialog = ja.JointApprovalDialog(pair(window), lambda e: ([BLOCKING] if e.target[1] == 'geo' else [], ''))
    qtbot.addWidget(dialog)
    for box in dialog.boxes:
        box.setChecked(True)
    dialog.confirm.setText('approve')
    assert not dialog.run_btn.isEnabled()


def test_a_blocking_finding_locks_the_workbench(window, core):  # noqa: F811
    with_findings(core, [BLOCKING])
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.decision_comment.setText('NTG above 1')
    assert not wb.approve_btn.isEnabled() and wb.reject_btn.isEnabled()


# ---------------------------------------------------------------- a real Core
@pytest.fixture
def paired(tmp_path, monkeypatch, qtbot):
    """A disposable workspace of the installed Core: a geo version and a well version whose QC warns (a well with no
    control events), both waiting for review, in one study."""
    pytest.importorskip('arsnt')
    try:
        from arsnt.contract import COMMANDS
    except ImportError:
        COMMANDS = {}
    if 'review approve-together' not in COMMANDS or 'qc_findings' not in COMMANDS['review readiness']['json']:
        pytest.skip('this ARSNT Core has no joint approval or justifications (agugun/arsnt#814, #815)')
    from arsnt.core import db as cdb, models
    from arsnt.core.files import register_file
    store = tmp_path / 'store'
    (store / 'qc').mkdir(parents=True)
    folder = store / 'studies' / 'S'
    folder.mkdir(parents=True)
    config = tmp_path / 'arsnt.toml'
    config.write_text(f'[paths]\ndatabase = "{tmp_path / "opm.db"}"\nfile_store = "{store}"\n')
    cdb.init_db(tmp_path / 'opm.db')
    con = cdb.connect(tmp_path / 'opm.db')
    g = models.create_version(con, 'geo', 'BOX', dict(unit_system='METRIC', grid_type='cartesian', nx=3, ny=3, nz=2,
                                                      dx=100, dy=100, dz=5, tops=2000))['version_id']
    models.write_tables(con, 'geo', g, 'geo_properties', [
        dict(keyword=k, const_value=v) for k, v in (('PORO', 0.2), ('PERMX', 100), ('PERMY', 100), ('PERMZ', 10))])
    w = models.create_version(con, 'well', 'WELLS', dict(unit_system='METRIC', geo_version_id=g,
                                                         start_date='2026-01-01'))['version_id']
    models.write_tables(con, 'well', w, 'wells', [
        dict(well_name=n, well_type='PRODUCER', preferred_phase='OIL', head_i=i, head_j=1, ref_depth=2000)
        for n, i in (('P1', 1), ('IDLE', 3))])
    models.write_tables(con, 'well', w, 'well_completions', [
        dict(well_name=n, event_date='2026-01-01', i=i, j=1, k1=1, k2=2, diameter=0.2)
        for n, i in (('P1', 1), ('IDLE', 3))])
    models.write_tables(con, 'well', w, 'well_events', [
        dict(well_name='P1', event_date='2026-01-01', mode='PREDICTION', control='ORAT', oil_rate=500, bhp=100)])
    for kind, vid in (('geo', g), ('well', w)):
        report = store / 'qc' / f'{kind}.html'
        report.write_text(f'<html>{kind}</html>')
        models.submit_for_review(con, kind, vid, register_file(con, report, 'qc_report'))
    con.execute("INSERT INTO studies(name, requirement, folder, spec_json) VALUES ('S', 'paired test', ?, ?)",
                (str(folder), json.dumps({'models': {'geo': 'BOX', 'well': 'WELLS'}})))
    con.commit()
    launcher = tmp_path / 'bin' / 'arsnt'
    launcher.parent.mkdir()
    launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n')
    launcher.chmod(0o755)
    monkeypatch.setenv('PATH', f'{launcher.parent}:/usr/bin:/bin')
    said = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: said.append(a[-1]) or QMessageBox.Ok)
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(config))
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    window.said, window.core_db, window.g, window.w = said, con, g, w
    return window


def statuses(window):
    return [window.core_db.execute(f'SELECT status FROM {k}_model_versions WHERE id = ?', (v,)).fetchone()[0]
            for k, v in (('geo', window.g), ('well', window.w))]


@pytest.mark.real_core
def test_a_real_core_approves_both_with_the_justification(paired):
    versions = paired._joint_candidates()
    assert [e.target[1] for e in versions] == ['geo', 'well'], paired.said
    found = {e.target[1]: paired._core_findings(e) for e in versions}
    assert found['geo'] == ([], '')
    (row,), why = found['well']
    assert why == '' and row['needs_justification'] and 'IDLE' in wj.describe(row)
    assert paired.execute_joint_approval(versions) is None                       # Core refuses: none given
    assert 'to justify' in paired.said[-1] and statuses(paired) == ['qc_ready', 'qc_ready']
    assert paired.execute_joint_approval(paired._joint_candidates(), comment='both',
                                         justifications={row['finding']: '-1 well idle by plan'}) is True
    assert statuses(paired) == ['approved', 'approved']
    from arsnt.core.models import review_readiness
    r = review_readiness(paired.core_db, 'well', paired.w)['recorded_decision']
    assert [j['justification'] for j in r['justifications']] == ['-1 well idle by plan']


@pytest.mark.real_core
def test_a_real_core_takes_one_from_the_dialog(paired):
    row = next(i for i, r in enumerate(paired.pending_review_rows) if r['kind'] == 'well')
    paired.pending_reviews.selectRow(row)

    def act(dialog):
        field, = dialog.findChild(wj.JustificationForm).fields.values()
        field.setText('idle by plan')
        next(e for e in dialog.findChildren(QLineEdit) if 'to confirm' in e.placeholderText()).setText('approve')
        button(dialog, 'Confirm').click()
    in_dialog(act)
    paired.open_decision_dialog(reject=False)
    assert statuses(paired) == ['qc_ready', 'approved'], paired.said


@pytest.mark.real_core
def test_a_real_workbench_takes_one(paired):
    """Core's own workbench server, through Studio's panel."""
    import threading
    from arsnt.core import config as cfgmod
    from arsnt.geo.review_app import ReviewApp, make_server
    from arsnt_studio.review_client import ReviewClient
    app = ReviewApp(cfgmod.load(str(paired.connection.config)), paired.w, token='tok318', kind='well', can_decide=True)
    server = make_server(app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        paired.tabs.setCurrentWidget(paired.workbench_page)
        paired.refresh()
        wb = paired.workbench_page
        wb.attach_client(ReviewClient(f'http://127.0.0.1:{server.server_address[1]}', 'tok318'), paired.w)
        wb.confirm_input.setText('WELLS v1')
        assert not wb.approve_btn.isEnabled()
        field, = wb.justify_form.fields.values()
        field.setText('idle by plan')
        assert wb.approve_btn.isEnabled(), wb.board_label.text()
        wb._submit_decision('approve')
    finally:
        server.shutdown()
        server.server_close()
    assert statuses(paired) == ['qc_ready', 'approved'], paired.said


@pytest.mark.real_core
def test_a_real_core_marks_what_blocks(paired):
    """A failed mandatory check in the submission's QC findings: Core says it blocks, and Studio locks Approve."""
    from arsnt.core import warning_review
    if 'blocks_approval' not in warning_review.FIELDS:
        pytest.skip('this ARSNT Core blocks on no check (agugun/arsnt#818)')
    report = paired.connection.file_store / 'qc'
    (report / 'qc_summary.json').write_text(json.dumps({'version_id': paired.g, 'findings': [
        {'area': 'properties', 'check': 'NTG within 0-1', 'status': 'fail', 'detail': '1.2'}]}))
    rows, why = paired._core_findings(next(e for e in paired._joint_candidates() if e.target[1] == 'geo'))
    assert why == '' and [r['blocks_approval'] for r in rows] == [True]
    versions = paired._joint_candidates()
    assert paired.execute_joint_approval(versions) is None
    assert 'mandatory QC check' in paired.said[-1] and statuses(paired) == ['qc_ready', 'qc_ready']
