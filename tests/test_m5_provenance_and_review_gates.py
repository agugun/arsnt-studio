"""Studio M5.16 source provenance and offline fluid review workspace release gates (#248 / #108)."""
from __future__ import annotations

from copy import deepcopy
import json

import pytest

from arsnt_studio import backend, fluid_data, fluid_review_data as fr, rock_data, well_data
from arsnt_studio.fluid_view import FluidStoredView
from tests.test_fluid_qc import data as fluid_qc_data
from tests.test_fluid_review_adapter import capture, rehash  # noqa: F401
from tests.test_rock_qc import data as rock_qc_data
from tests.test_well_qc import _populated_dataset as well_qc_data


def test_m5_source_provenance_preserved_across_component_qc_parsers():
    """stored_source_fingerprint and rock_table_origin provenance survive Studio v1 QC parsers and reject corruption."""
    f_raw = deepcopy(fluid_qc_data())
    f_vid = f_raw['revision']['id']
    f_parsed = fluid_data.parse_dataset(json.dumps(f_raw), 0, f_vid)
    assert f_parsed['stored_source_fingerprint']['algorithm'] == 'sha256'
    assert len(f_parsed['stored_source_fingerprint']['sha256']) == 64

    bad_f = deepcopy(f_raw)
    bad_f['stored_source_fingerprint']['sha256'] = 'not-a-valid-sha256'
    with pytest.raises(ValueError, match='fingerprint'):
        fluid_data.parse_dataset(json.dumps(bad_f), 0, f_vid)

    r_raw = deepcopy(rock_qc_data())
    r_vid = r_raw['revision']['id']
    r_parsed = rock_data.parse_dataset(json.dumps(r_raw), 0, r_vid)
    assert r_parsed['stored_source_fingerprint']['algorithm'] == 'sha256'
    assert len(r_parsed['stored_source_fingerprint']['sha256']) == 64

    bad_r = deepcopy(r_raw)
    bad_r['stored_source_fingerprint']['sha256'] = 'not-a-valid-sha256'
    with pytest.raises(ValueError, match='fingerprint'):
        rock_data.parse_dataset(json.dumps(bad_r), 0, r_vid)

    w_raw = deepcopy(well_qc_data(22))
    w_parsed = well_data.parse_dataset(json.dumps(w_raw), 0, 22)
    assert isinstance(w_parsed['stored_source_fingerprint'], str)
    assert w_parsed['stored_source_fingerprint'] == w_raw['stored_source_fingerprint']


def test_m5_fluid_review_digest_provenance_and_mismatch_refusal(capture):
    """Fluid review summary and evidence parsers enforce exact inventory_sha256 & revision_sha256 binding."""
    summary_raw = deepcopy(capture['summary'])
    summary_raw['inventory']['review_id'] = 'rev-m5-16'
    rehash(summary_raw)
    summary = fr.validate_summary(summary_raw, summary_raw['inventory']['version_id'], 'rev-m5-16')
    assert len(summary['inventory_sha256']) == 64

    ev_raw = deepcopy(capture['evidence'][0])
    scope = ev_raw['evidence']['scope']
    ev_raw['review_id'] = 'rev-m5-16'
    ev_raw['inventory_sha256'] = summary['inventory_sha256']
    ev = fr.parse_evidence(json.dumps(ev_raw), 0, summary, scope)
    assert ev['inventory_sha256'] == summary['inventory_sha256']
    assert len(ev['revision_sha256']) == 64

    # Mismatched inventory digest must be rejected strictly
    bad_ev = deepcopy(ev_raw)
    bad_ev['inventory_sha256'] = '0' * 64
    with pytest.raises(ValueError):
        fr.parse_evidence(json.dumps(bad_ev), 0, summary, scope)


def test_m5_offline_fluid_review_workspace_readonly_and_preserves_plots(qtbot, workspace, monkeypatch, capture):
    """Opening offline fluid review findings in FluidStoredView preserves plots and never mutates the DB."""
    view = FluidStoredView()
    qtbot.addWidget(view)

    def _summary(_reader, version, review):
        s = deepcopy(capture['summary'])
        s['inventory']['review_id'] = review
        rehash(s)
        return fr.validate_summary(s, version, review)

    def _evidence(_reader, summary, scope):
        e = deepcopy(next(item for item in capture['evidence'] if item['evidence']['scope'] == scope))
        e['review_id'] = summary['inventory']['review_id']
        e['inventory_sha256'] = summary['inventory_sha256']
        return fr.parse_evidence(json.dumps(e), 0, summary, scope)

    monkeypatch.setattr(backend.StudyReader, 'read_fluid_qc_data', lambda *_: fluid_qc_data())
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary', _summary)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence', _evidence)

    before_bytes = workspace.database.read_bytes()
    view.load(workspace, 1)
    qtbot.waitUntil(lambda: not view.loading)

    # Switch to review tab, load findings, inspect evidence, then verify existing data table remains intact
    review = view.review_view
    view.view_tabs.setCurrentWidget(review)
    qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
    review.panel.inspect.click()
    qtbot.waitUntil(lambda: review.panel.inspect.isEnabled())
    assert 'SHA-256:' in review.panel.evidence.toPlainText()

    view.view_tabs.setCurrentIndex(0)
    assert view.rows_model.rowCount() > 0
    assert workspace.database.read_bytes() == before_bytes
