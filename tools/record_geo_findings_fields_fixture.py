"""Record Core's own review-API answers for Studio's findings table with observed values, limits and evidence
(M0D.13, #194).

Needs ARSNT Core importable at agugun/arsnt#529 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every call in the fixture is
one Studio makes. Two models, with the findings Core's QC notebooks wrote:
  imported  #139's synthetic 3x2x2 corner-point grid (tools/record_geo_finding_fixture.py): porosity, permeability
            and kv/kh warns, a layer without active cells, passing checks and "n/a" findings
  built     #162's model built from Core's synthetic tops and logs (tools/record_geo_tables_fixture.py): the tops
            misfit against TOP_WARN/TOP_FAIL, NTG's range
Steps: the workbench opens each model (its findings table from meta) and a finding is clicked. Temporary paths are
replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_findings_fields_fixture.py \
    tests/fixtures/geo-findings-fields.json.gz
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).parent
sys.path.insert(0, str(TOOLS.parent))


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TABLES = _load('tables_rec', 'record_geo_tables_fixture.py')
FINDING = _load('finding_rec', 'record_geo_finding_fixture.py')
FILTERS = _load('filters_rec', 'record_geo_filters_fixture.py')


def build(tmp: Path) -> dict:
    cfg, (v1, _v2) = FINDING.build(tmp / 'imported')
    return {'imported': (cfg, v1), 'built': TABLES.build(tmp / 'tables')['built']}


def _click(w, key: str):
    for r in range(w.findings_table.rowCount()):
        if f'{w.findings_table.item(r, 0).text()}: {w.findings_table.item(r, 1).text()}' == key:
            w._on_finding_clicked(r, 0)
            return
    raise SystemExit(f'no finding {key}')


def drive(w, name: str, meta: dict, data: dict):
    """The workbench steps the tests replay."""
    if not any('limits' in f for f in meta.get('findings') or []):
        raise SystemExit("Core's findings carry no limits (agugun/arsnt#529?)")
    _click(w, 'properties: Porosity within 0-0.4' if name == 'imported' else 'surfaces: Surfaces honour the well tops')


def record(out: Path):
    from PySide6.QtWidgets import QApplication
    from arsnt.geo.review_app import ReviewApp
    from arsnt_studio.workbench import NativeQCWorkbench
    QApplication.instance() or QApplication([])
    calls = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        for name, (cfg, vid) in build(root).items():
            app = ReviewApp(cfg, vid, token='T')
            w = NativeQCWorkbench()
            w.resize(1300, 860)
            w.show()
            w.set_active(True)
            w.attach_client(FILTERS.recording_client(app, name, calls), vid)
            drive(w, name, w._meta, app.data(vid))
            w.close()
            app.con.close()
        calls = json.loads(json.dumps(calls).replace(str(root), '<workspace>'))   # no temporary paths
    try:
        commit = subprocess.run(['git', '-C', str(Path(__import__('arsnt').__file__).parents[1]), 'rev-parse', 'HEAD'],
                                capture_output=True, text=True).stdout.strip() or None
    except OSError:
        commit = None
    from arsnt import __version__
    seen, unique = set(), []
    for c in calls:                                               # one answer per request
        key = json.dumps([c['model'], c['method'], c['path'], c['body']], sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(c)
    text = json.dumps({'fixture': 'geo-findings-fields', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
