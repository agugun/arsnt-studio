"""What the tabs of the initialization view that read their own Core command share (#304, #306): the read, started when
the tab is opened and stopped when the page moves on, and the check that an answer is of the view the page shows.
"""
from __future__ import annotations

from functools import partial

from PySide6.QtCore import QSize, Qt, QThreadPool, Signal
from PySide6.QtWidgets import QSizePolicy, QWidget

from .backend import Connection, CoreCancel
from .init_state_view import REPLACED
from .sim_state_view import ReadState, _stop_all


class InitCoreTab(QWidget):
    """A subclass sets READ (the StudyReader method), NONE_LOADED and WHAT, and gives clear(message) and set_data."""
    READ = ''
    NONE_LOADED = ''
    WHAT = ''
    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.target: tuple[Connection, int] | None = None
        self.data: dict | None = None
        self.view_sha256: str | None = None            # of the view the page shows
        self._generation = 0
        self._cancels: dict[int, CoreCancel] = {}
        self.destroyed.connect(partial(_stop_all, self._cancels))
        # the height the page's other tabs need, as the Initial State tab does (#298)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), 0)    # as above: QTabWidget asks for this whatever the policy

    def clear(self, message: str) -> None:
        raise NotImplementedError

    def set_data(self, data: dict) -> None:
        raise NotImplementedError

    def stop_reads(self) -> None:
        _stop_all(self._cancels)

    def invalidate(self, message: str = '') -> None:
        self._generation += 1
        self.stop_reads()
        self.target = None
        self.clear(message or self.NONE_LOADED)

    def load(self, connection: Connection, deck_id: int, view_sha256: str | None = None) -> None:
        self.invalidate('Reading from ARSNT Core…')
        self.target, self.view_sha256 = (connection, deck_id), view_sha256
        job = ReadState(self._generation, connection, deck_id, read=self.READ)
        self._cancels[self._generation] = job.cancel
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    @property
    def busy(self) -> bool:
        return bool(self._cancels)

    def _finished(self, generation: int, answer, error: str) -> None:
        self._cancels.pop(generation, None)
        if generation != self._generation or self.target is None:
            return                                     # another deck, or the page moved on
        if isinstance(answer, dict):
            self.clear(answer['not_declared'])
        elif error:
            self.clear(f'Could not read the {self.WHAT}: {error}')
        elif self.view_sha256 is not None and answer[0]['view_sha256'] != self.view_sha256:
            self.clear(REPLACED)
        else:
            self.set_data(answer[0])
        self.changed.emit()
