"""Run the bounded read-only readiness query away from the Qt UI thread."""
from PySide6.QtCore import QObject, QRunnable, Signal
from .backend import StudyReader


class Signals(QObject):
    finished = Signal(int, object, str)


class ReadReadiness(QRunnable):
    def __init__(self, generation, connection, target):
        super().__init__()
        self.generation, self.connection, self.target = generation, connection, target
        self.signals = Signals()

    def run(self):
        try:
            data = StudyReader(self.connection).read_review_readiness(self.target)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, data, '')
