"""Whether a human review decision can be recorded on a target, and why not (#32).

Pure functions over a study snapshot, with no GUI. Core is the authority: every rule here either restates a refusal
Core makes, so the engineer sees it before typing the confirmation, or is a Studio guard that keeps a decision from
reaching the wrong target. Core refuses:
- a model version that is not qc_ready (models.decide, the approvals_require_qc_ready trigger);
- a rejection without a reason (models.decide, init_review.reject);
- an initial-state decision on a deck that already has one standing (init_review._record): an acceptance that is no
  longer the deck's (its view made again with other results, its files or Flow options changed) doesn't stand, and
  the deck waits again (agugun/arsnt#341, #345); only Core can tell, and the board asks it (`review list --json`, #73);
- approving a version with open "change" comments, and any decision on a version without a QC report: since
  agugun/arsnt#336 on every path (models.decide), the terminal's `arsnt review approve` as well as the workbench.
Studio's own guards: a stale or disconnected board, a target no longer on the board, and a version superseded by a
newer qc_ready or approved version of the same model (approval only: rejecting an old version stays possible).

Before recording, the caller reads the study again and asks `changed` whether anything the engineer saw moved,
the evidence included (the QC report's ID and hash, the initialisation view's hash). Between that last read and Core's
write a change can still slip in. For a model version Core closes it (agugun/arsnt#336, #339) by checking, in the
transaction that records the decision, what the caller says it showed: the terminal the report and submission it
printed or was given (--qc-report, --submitted: the Reviews page, #71), Studio's workbench those its decision bar
showed (#69). For a deck's initial state Core compares the view's digest (--view-sha256) again inside the
transaction that records the decision, and its run gate runs a deck only while the view, the deck's files and its
Flow options are still those accepted (agugun/arsnt#341).
"""
from __future__ import annotations

from dataclasses import dataclass, field

MODEL, DECK = 'Model QC', 'Initial state'
# Core's reason (agugun/arsnt init_review.REMADE) for an acceptance that is no longer the deck's only because its view
# was made again: the view is the deck's, and Core records a decision on it. For any other reason (the deck's files or
# Flow options changed, the view is gone or older than #341) Core refuses until the view is made again (`_ready`).
REMADE = 'its initialisation view was made again, with other results'


def next_step(deck_id: int, since: str) -> str:
    """What a deck waiting again needs, as Core's `init_review.next_step` says it."""
    if since == REMADE:
        return f'look at its view and accept it again (`arsnt review accept-init {deck_id}`)'
    return (f'make its initialisation view again (`arsnt deck init {deck_id}`), then look at it and accept it '
            f'(`arsnt review accept-init {deck_id}`)')


@dataclass
class Eligibility:
    target: tuple                     # (MODEL, kind, version_id) or (DECK, 'deck', deck_id)
    title: str                        # 'fluid SPE1_Oil v2 (version ID 102)'
    status: str                       # Core's status of the target, or '' when it isn't on the board
    approve: bool = False
    reject: bool = False
    blockers: list = field(default_factory=list)     # why approval (or any decision) can't be recorded now
    notes: list = field(default_factory=list)        # worth knowing, blocks nothing
    confirm_word: str = 'approve'                     # what the engineer types for Core's confirmation
    has_qc_report: bool = True
    evidence: tuple = ()                              # the QC report (ID, hash, submission) or the view's hash

    @property
    def state(self) -> tuple:
        """What the engineer decided on: compared again before recording."""
        return (self.target, self.title, self.status, self.evidence, self.approve, self.reject, tuple(self.blockers))

    def summary(self) -> str:
        if self.approve:
            return f'{self.title}: {self.status}, eligible for a decision.'
        if self.reject:
            return f'{self.title}: {self.status}, approval blocked; rejecting is possible.'
        return f'{self.title}: no decision can be recorded now.'


def eligibility(snapshot, target: tuple, *, fresh: bool = True, connected: bool = True,
                stale_reason: str = '') -> Eligibility:
    reviews = (snapshot or {}).get('reviews') or {}
    if target[0] == MODEL:
        e = _model(reviews, target)
    else:
        e = _deck(reviews, target)
    if not connected:
        e.blockers.insert(0, 'Studio is not connected to an ARSNT workspace.')
        e.approve = e.reject = False
    elif not fresh:
        e.blockers.insert(0, 'The board is stale' + (f' ({stale_reason})' if stale_reason else '')
                          + ': refresh before deciding.')
        e.approve = e.reject = False
    return e


def _model(reviews, target) -> Eligibility:
    _, kind, vid = target
    versions = [m for m in reviews.get('model_versions') or [] if m.get('kind') == kind]
    row = next((m for m in versions if m.get('version_id') == vid), None)
    if row is None:
        return Eligibility(target, f'{kind} version ID {vid}', '',
                           blockers=[f'{kind} version ID {vid} is not a model of this study any more.'])
    title = f"{kind} {row['model_name']} v{row['version']} (version ID {vid})"
    # the report (ID, hash) and the submission (qc_ready_at, agugun/arsnt#339): a resubmission with the same report
    # is another submission, and the terminal decision is told which one was shown (#71)
    e = Eligibility(target, title, row['status'], evidence=(row.get('qc_report_file_id'), row.get('qc_report_sha256'),
                                                            row.get('qc_ready_at')))
    if row['status'] != 'qc_ready':
        e.blockers.append(f"v{row['version']} is {row['status']}: it is not waiting for a decision.")
        return e
    e.has_qc_report = bool(row.get('has_qc_report') or row.get('qc_report_file_id'))
    if not e.has_qc_report:                  # Core refuses any decision without one, on every path (#69)
        e.blockers.append(f"v{row['version']} has no QC report recorded: Core records no decision on it.")
        return e
    e.reject = True
    newer = [m for m in versions if m['model_name'] == row['model_name'] and m['version'] > row['version']]
    superseding = [m for m in newer if m['status'] in ('qc_ready', 'approved')]
    if superseding:
        m = max(superseding, key=lambda m: m['version'])
        e.blockers.append(f"Superseded by v{m['version']} ({m['status']}, version ID {m['version_id']}): review "
                          'that version. Rejecting this one is still possible.')
    e.notes += [f"v{m['version']} is {m['status']} (version ID {m['version_id']})." for m in newer
                if m not in superseding]
    open_fb = [f for f in reviews.get('feedback') or []
               if f.get('model_kind') == kind and f.get('version_id') == vid and (f.get('status') or 'open') == 'open']
    for f in open_fb:
        if f.get('severity') == 'change':
            e.blockers.append(f"Open change comment #{f['id']}: {f.get('comment') or ''} (answer it before "
                              'approving; rejecting is possible).')
        else:
            e.notes.append(f"Open {f.get('severity') or 'note'} #{f['id']}: {f.get('comment') or ''}")
    e.approve = not e.blockers
    return e


def _deck(reviews, target) -> Eligibility:
    _, _, deck_id = target
    row = next((d for d in reviews.get('pending_decks') or [] if d.get('id') == deck_id), None)
    title = f"initial state of deck #{deck_id}" + (f" ({row['name']})" if row and row.get('name') else '')
    if row is None:
        return Eligibility(target, title, '', confirm_word='accept',
                           blockers=[f'Deck #{deck_id} is no longer waiting for an initial-state decision.'])
    view = row.get('init_view_sha256')
    if not view:            # Core refuses either decision until the view exists (init_review._view)
        return Eligibility(target, title, 'no initialisation view', confirm_word='accept',
                           blockers=[f'Deck #{deck_id} has no initialisation view: make it with '
                                     f'`arsnt deck init {deck_id}`, look at it, then decide.'])
    if row.get('since'):    # accepted, but no longer the deck's (#73)
        status = f"waiting again: since its acceptance, {row['since']}"
        if row['since'] != REMADE:      # Core refuses a decision on a view that isn't the deck's (_ready)
            return Eligibility(target, title, status, confirm_word='accept',
                               blockers=[f'Deck #{deck_id}: {next_step(deck_id, row["since"])}.'])
        return Eligibility(target, title, status, approve=True, reject=True, confirm_word='accept', evidence=(view,))
    return Eligibility(target, title, 'awaiting decision', approve=True, reject=True, confirm_word='accept',
                       evidence=(view,))


def changed(before: Eligibility, after: Eligibility, action: str) -> str | None:
    """Why the decision must not go ahead after a fresh read, or None. action: 'approve' (accept) or 'reject'."""
    if after.target != before.target:
        return 'the decision target changed'
    allowed = after.approve if action == 'approve' else after.reject
    if not allowed:
        return '; '.join(after.blockers) or f'{after.title} can no longer be decided'
    if after.evidence != before.evidence:
        return (f'the evidence of {after.title} changed since you opened the decision (a new QC report, a '
                'resubmission, or a new initialisation view): look at it again')
    if after.state != before.state:
        what = [b for b in after.blockers if b not in before.blockers]
        return (f'{after.title} changed since you opened the decision'
                + (': ' + '; '.join(what) if what else f' (now {after.status})'))
    return None


def shown(e: Eligibility) -> dict:
    """What the engineer was shown, as Core's terminal decision takes it (agugun/arsnt#339): the QC report's file ID
    and the submission time for a model version, the initialisation view's sha256 for a deck. Empty values are left
    out, never passed empty (Core refuses an empty one)."""
    if e.target[0] == MODEL:
        report, _sha, submitted = (tuple(e.evidence) + (None, None, None))[:3]
        return {k: v for k, v in (('qc_report', report), ('submitted', submitted)) if v not in (None, '')}
    view = (tuple(e.evidence) + (None,))[0]
    return {'view_sha256': view} if view else {}


def shown_text(e: Eligibility) -> str:
    """What the decision is bound to, in words, for the engineer to see before confirming (#71 review)."""
    v = shown(e)
    if 'view_sha256' in v:
        return f"initialisation view {v['view_sha256'][:12]}… (sha256)"
    if v:
        return (f"QC report file {v.get('qc_report', '?')}, submitted {v.get('submitted', '(time unknown)')} UTC")
    return 'what Core holds when it asks (no report or submission recorded)'
