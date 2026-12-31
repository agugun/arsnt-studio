"""Approve several model versions together: one confirmation, all recorded or none (#318, agugun/arsnt#814)."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QScrollArea,
                               QVBoxLayout, QWidget)

from . import review_decision as rd
from .warning_justifications import JustificationForm

WORD = 'approve'


def candidates(snapshot, **state) -> list[rd.Eligibility]:
    """The waiting versions that can be approved now, in the study's order."""
    rows = ((snapshot or {}).get('reviews') or {}).get('pending_models') or []
    found = [rd.eligibility(snapshot, (rd.MODEL, r['kind'], r['version_id']), **state) for r in rows]
    return [e for e in found if e.approve]


class JointApprovalDialog(QDialog):
    """findings_of(e) reads Core's findings of a version: (rows, why they couldn't be read or '')."""

    def __init__(self, versions: list[rd.Eligibility], findings_of, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Approve together')
        self.resize(640, 520)
        self._findings_of = findings_of
        self.versions = versions
        self.boxes: list[QCheckBox] = []
        self.forms: list[JustificationForm | None] = [None] * len(versions)
        layout = QVBoxLayout(self)
        intro = QLabel('Choose two or more versions. ARSNT Core approves all of them or none, each on the QC report '
                       'and submission shown here.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        body = QWidget()
        self._body = QVBoxLayout(body)
        self._slots = []
        for i, e in enumerate(versions):
            box = QCheckBox(e.title)
            box.toggled.connect(lambda on, i=i: self._chosen(i, on))
            self.boxes.append(box)
            self._body.addWidget(box)
            shown = QLabel('\n'.join([f'Decides on: {rd.shown_text(e)}', *(f'· {n}' for n in e.notes)]))
            shown.setWordWrap(True)
            self._body.addWidget(shown)
            slot = QVBoxLayout()
            self._slots.append(slot)
            self._body.addLayout(slot)
        self._body.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        form = QFormLayout()
        self.comment = QLineEdit()
        self.comment.setPlaceholderText('Optional review comment, recorded with each approval…')
        self.confirm = QLineEdit()
        self.confirm.setPlaceholderText(f"Type '{WORD}' to confirm")
        self.confirm.textChanged.connect(self._sync)
        form.addRow('Comment:', self.comment)
        form.addRow(f"Type '{WORD}':", self.confirm)
        layout.addLayout(form)
        buttons = QDialogButtonBox()
        self.run_btn = buttons.addButton('Confirm && approve together', QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Close)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._sync()

    def _chosen(self, i: int, on: bool):
        if on and self.forms[i] is None:
            rows, why = self._findings_of(self.versions[i])
            form = JustificationForm(height=220)
            form.show_findings(rows)
            form.changed.connect(self._sync)
            self.forms[i] = form
            self._slots[i].addWidget(form)
            if why:
                note = QLabel(f'⚠ {why}')
                note.setWordWrap(True)
                self._slots[i].addWidget(note)
        if self.forms[i] is not None:
            self.forms[i].set_editable(on)
        self.confirm.clear()                         # typed for another choice
        self._sync()

    def _on(self) -> list[int]:
        return [i for i, box in enumerate(self.boxes) if box.isChecked()]

    def _sync(self):
        on = self._on()
        self.run_btn.setEnabled(len(on) >= 2 and all(self.forms[i].complete() for i in on)
                                and self.confirm.text().strip().lower() == WORD)

    def chosen(self) -> list[rd.Eligibility]:
        return [self.versions[i] for i in self._on()]

    def justifications(self) -> dict[str, str]:
        return {k: v for i in self._on() for k, v in self.forms[i].justifications().items()}
