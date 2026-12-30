"""The "Initial State" tab of the initialization view (#298): Core's slices of a deck's initial state
(`arsnt deck init-state`, agugun/arsnt#747), in the restart state view a run has.

The view has one report step and opens no well, so the step choice and the wells are left out. Every answer carries
the hash of the initialization view it was read from: one of another view than the page shows is never drawn, and the
tab asks for a refresh.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QSizePolicy, QWidget

from .backend import Connection
from .sim_state_view import NativeSimStateView

REPLACED = ('The initialization view was made again since this page was loaded. Refresh the page to see the new one; '
            'nothing of it is drawn here.')


class NativeInitStateView(NativeSimStateView):
    READ = 'read_init_state'
    NONE_LOADED = 'No initial state loaded.'
    LISTING_TEXT = "the deck's initial state"
    STATE_TEXT = 'initial state'
    INIT_TEXT = "the initialization view's INIT file"

    def __init__(self, parent: QWidget | None = None):
        self.view_sha256: str | None = None            # of the view the page shows; the listing's, if not given
        super().__init__(parent)
        self.step_label.hide()
        self.step_combo.hide()
        self.wells_check.setChecked(False)
        self.wells_check.hide()
        self.form.setRowVisible(self.fields['Wells in slice'], False)
        self.form.labelForField(self.fields['Run']).setText('Deck')
        self.currency_label = QLabel('')
        self.currency_label.setWordWrap(True)
        self.currency_label.setVisible(False)
        self.layout().insertWidget(1, self.currency_label)
        # the height the page's other tabs need: a taller page stretches every view of the workbench it scrolls with
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), 0)    # as above: QTabWidget asks for this whatever the policy

    def _details(self, panel: QWidget) -> QWidget:
        """The page gives a plot tab a part of its height: the details scroll."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(340)                    # the names and a readable value beside them
        scroll.setWidget(panel)
        return scroll

    def load(self, connection: Connection, deck_id: int, view_sha256: str | None = None) -> None:
        self.view_sha256 = view_sha256
        super().load(connection, deck_id)

    def refresh(self) -> None:
        if self.target:
            self.load(*self.target)                    # whichever view is there now

    def clear(self, message: str) -> None:
        super().clear(message)
        if hasattr(self, 'currency_label'):            # not yet made when the base first clears
            self.currency_label.setVisible(False)

    def _replaced(self, data: tuple) -> bool:
        shas = {d['view_sha256'] for d in data if d is not None}
        if self.view_sha256 is None and len(shas) == 1:
            self.view_sha256 = next(iter(shas))
        if shas == {self.view_sha256}:
            return False
        self._cache.clear()
        self.clear(REPLACED)
        return True

    def _set_owner(self, data: dict) -> None:
        deck = data['deck']
        self.fields['Run'].setText(f"#{deck['id']} · {deck['name']}")
        stale = data.get('view_current') is False
        if stale:
            self.currency_label.setText(
                'This is the initial state of the deck as it was: '
                f"{data.get('view_not_current_reason') or 'no reason given'}. "
                f"Make the view again: arsnt deck init {deck['id']}.")
        self.currency_label.setVisible(stale)

    def source_text(self) -> str:
        return f"from deck #{self.target[1]}'s initial state"
