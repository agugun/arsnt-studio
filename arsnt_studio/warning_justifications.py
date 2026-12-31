"""What QC found in a submitted version, and the engineer's justification of each material warning (#318).

Core lists the findings, says which need a justification, and records them with the approval (agugun/arsnt#815).
Studio shows them and passes the text on: it classes nothing. An older Core lists none, and approving is as before.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

FIELD = 'qc_findings'
WORDS = {'mandatory': 'Mandatory check', 'material': 'Material warning', 'advisory': 'Advisory'}

BLOCKS = '. It blocks approval: the version is corrected and resubmitted, or rejected.'


def declared_by(contract: dict | None) -> bool:
    """Whether Core's `review readiness` gives the findings."""
    command = ((contract or {}).get('commands') or {}).get('review readiness') or {}
    return FIELD in (command.get('json') or [])


def parse(rows) -> list[dict]:
    """Core's findings, or ValueError when they are out of form: never a guess about what needs a justification."""
    if not isinstance(rows, list) or not all(
            isinstance(r, dict) and isinstance(r.get('finding'), str) and r['finding']
            and isinstance(r.get('text'), str) and isinstance(r.get('status'), str)
            and type(r.get('needs_justification')) is bool
            and type(r.get('blocks_approval', False)) is bool for r in rows):       # agugun/arsnt#818
        raise ValueError("Core's QC findings are out of form.")
    return rows


def describe(row: dict) -> str:
    kind = WORDS.get(row.get('class'), 'Not classed')
    where = f" ({row['where']})" if row.get('where') else ''
    return f"{kind}, {row['status']}: {row['text']}{where}"


class JustificationForm(QScrollArea):
    """The findings, with a field for each that needs a justification. What was typed stays while the finding does:
    its id covers the version and the submission, so a resubmission's fields start empty."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None, *, height: int = 180):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(80)
        self._height = height
        self._rows: list[dict] = []
        self.fields: dict[str, QLineEdit] = {}
        self.show_findings([])

    def show_findings(self, rows: list[dict]):
        if rows == self._rows and self.widget() is not None:
            return
        typed = {k: f.text() for k, f in self.fields.items()}
        self._rows, self.fields = list(rows), {}
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        # what blocks first, then what needs an answer, then failures, then the rest
        for row in sorted(rows, key=lambda r: (not r.get('blocks_approval'), not r['needs_justification'],
                                               r['status'] != 'fail')):
            label = QLabel(describe(row) + (BLOCKS if row.get('blocks_approval') else ''))
            label.setTextFormat(Qt.PlainText)            # a modeler's text, never markup
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if row['needs_justification'] or row.get('class') == 'mandatory':
                label.setStyleSheet('color: #9B1C1C; font-weight: 600;')
            layout.addWidget(label)
            if row['needs_justification']:
                field = QLineEdit(typed.get(row['finding'], ''))
                field.setPlaceholderText('Why is this acceptable? (needed to approve)')
                field.setAccessibleName(f"Justification: {row['text']}")
                field.setMinimumWidth(80)
                field.textChanged.connect(self.changed)
                layout.addWidget(field)
                self.fields[row['finding']] = field
        layout.addStretch()
        self.setWidget(body)
        self.setVisible(bool(rows))
        self.setFixedHeight(min(self._height, 12 + 30 * (len(rows) + self.blocked()) + 32 * len(self.fields)))

    def set_editable(self, on: bool):
        for field in self.fields.values():
            field.setEnabled(on)

    def blocked(self) -> bool:
        """Whether Core says a finding blocks the approval (a failed mandatory check)."""
        return any(r.get('blocks_approval') for r in self._rows)

    def complete(self) -> bool:
        """Whether an approval can go to Core: nothing blocks it, and each justification is given."""
        return not self.blocked() and all(f.text().strip() for f in self.fields.values())

    def justifications(self) -> dict[str, str]:
        return {k: f.text().strip() for k, f in self.fields.items() if f.text().strip()}
