"""Pending initialization must be reachable before Reviews has been opened."""
import pytest
from PySide6.QtWidgets import QInputDialog

from tests.test_review_decision import db, window  # noqa: F401


@pytest.fixture(autouse=True)
def single_pending_deck(window):
    # The shared fixture also links a scenario deck awaiting review.
    db(window, "INSERT INTO init_reviews VALUES (3,9,'accepted')")


def actions(w, adopted=None):
    w.tabs.setCurrentWidget(w.workflow_page)
    w.refresh()
    result = '{"deck_id": %s}' % adopted if adopted else None
    return {a[0]: a[2] for a in w.workflow_actions_for(
        dict(task='deck', status='in_progress', result_json=result))}


LABEL = 'Inspect Init & FIP QA/QC'


def test_pending_deck_without_reviews(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window.workbench_page, 'open_stored_init', lambda conn, did: opened.append(did))
    for _ in range(2):
        callbacks = actions(window)
        assert 'reviews' not in window.current
        callbacks[LABEL]()
        assert window._stored_review_context[2]['core_id'] == 10
    assert opened == [10, 10]


def test_pending_does_not_replace_adopted(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, 'launch_stored_init', opened.append)
    callbacks = actions(window, 12)
    callbacks['Inspect adopted deck #12']()
    callbacks[LABEL]()
    assert opened == [12, 10]


def test_multiple_decks_require_explicit_choice(window, monkeypatch):
    db(window, 'DELETE FROM init_reviews WHERE deck_id=12')
    opened = []
    monkeypatch.setattr(window, 'launch_stored_init', opened.append)
    choose = actions(window)[LABEL + '…']
    monkeypatch.setattr(QInputDialog, 'getItem', lambda *args: ('', False))
    choose()
    assert not opened
    monkeypatch.setattr(QInputDialog, 'getItem', lambda *args: ('Deck #10 — SPE1', True))
    choose()
    assert opened == [10]


def test_changed_init_bytes_refuse_old_shortcut(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, 'launch_stored_init', opened.append)
    click = actions(window)[LABEL]
    (window.ws.file_store / 'init_views/SPE1_deck10/init_view.json').write_text('{}')
    click()
    assert not opened
