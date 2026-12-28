"""M5.13 packaging, license/dependency hygiene, and offline performance smoke gate (#246 / #108)."""
from __future__ import annotations

import json
import time
import tomllib
from pathlib import Path

from arsnt_studio import app as studio_app
from arsnt_studio import init_data, sim_data, well_data
from arsnt_studio.init_view import NativeInitQCView
from arsnt_studio.sim_view import NativeSimQCView
from arsnt_studio.well_view import NativeWellQCView
from tests.test_init_qc import _accepted_dataset
from tests.test_sim_qc import _done_dataset
from tests.test_well_qc import _populated_dataset

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_m5_packaging_metadata_entrypoint_and_clean_dependencies():
    pyproject = tomllib.loads((REPO_ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    project = pyproject['project']

    assert project['name'] == 'arsnt-studio'
    assert project['license'] == 'GPL-3.0-or-later'
    assert project['requires-python'] == '>=3.11'
    assert project['scripts']['arsnt-studio'] == 'arsnt_studio.app:main'
    assert callable(studio_app.main)

    # Local-only lightweight Qt runtime: no commercial, cloud, AI, or heavy scientific deps in Studio
    deps = project['dependencies']
    assert len(deps) == 1
    assert deps[0].startswith('PySide6-Essentials')
    forbidden = ('openai', 'anthropic', 'boto3', 'google-cloud', 'numpy', 'pandas', 'matplotlib', 'PySide6-Addons')
    joined = ' '.join(deps).lower()
    for token in forbidden:
        assert token.lower() not in joined

    assert (REPO_ROOT / 'LICENSE').is_file()
    assert (REPO_ROOT / 'README.md').is_file()


def test_m5_offline_dataset_parse_and_view_instantiation_budget(qtbot):
    """Offline QC dataset parsing and native view instantiation stay fast with no Core subprocess or network."""
    w_raw = _populated_dataset(42)
    w_raw['well_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 0},
        'checks': [{'area': 'trajectory', 'check': 'md_monotonic', 'well_name': 'P-1', 'status': 'pass', 'detail': 'ok'}],
    }
    s_raw = _done_dataset(7)
    s_raw['summary_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 0},
        'checks': [{'vector': 'FPR', 'check': 'pressure_non_negative', 'status': 'pass', 'detail': 'ok'}],
    }
    i_raw = _accepted_dataset(5)
    i_raw['deck_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 0},
        'checks': [{'area': 'components', 'check': 'components_approved', 'status': 'pass', 'detail': 'ok'}],
    }

    well_blob = json.dumps(w_raw)
    sim_blob = json.dumps(s_raw)
    init_blob = json.dumps(i_raw)

    t0 = time.perf_counter()

    w_ds = well_data.parse_dataset(well_blob, 0, 42)
    w_view = NativeWellQCView()
    qtbot.addWidget(w_view)
    w_view.set_dataset(w_ds)
    assert w_view.export_checks_btn.isEnabled()

    s_ds = sim_data.parse_dataset(sim_blob, 0, 7)
    s_view = NativeSimQCView()
    qtbot.addWidget(s_view)
    s_view.set_dataset(s_ds)
    assert s_view.export_checks_btn.isEnabled()

    i_ds = init_data.parse_dataset(init_blob, 0, 5)
    i_view = NativeInitQCView()
    qtbot.addWidget(i_view)
    i_view.set_dataset(i_ds)
    assert i_view.export_deck_checks_btn.isEnabled()

    elapsed = time.perf_counter() - t0
    assert elapsed < 5.0, f'Offline QC parse + view instantiation took {elapsed:.2f}s (budget 5.0s)'
