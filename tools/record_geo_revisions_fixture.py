"""Record Core's own review-API answers for Studio's revision comparison tests (M0D.11, #179).

Needs ARSNT Core importable at agugun/arsnt#524 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every spec in the fixture is
one Studio sends. Two models, each with versions Core makes itself:
  imported  Core's synthetic 6 x 5 x 3 corner-point grid imported twice into one model: v2 has cell (4, 3, 2) made
            inactive, PORO + 0.01 in layer 3 and SATNUM 1 -> 2 at (1, 1, 1), so the comparison has every kind of row
  built     #146's built model (v1), v2 rebuilt from an accepted proposal that changes kv/kh only (the layering
            kept), and v3 from one that changes the layering (Core refuses the cell-for-cell comparison)
Steps (the workbench on each model's v2): the revision comparison against v1; a row's diff map; a click on a cell
active in one version only; on the built model, the comparison against v3 (refused). Temporary paths are replaced
by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_revisions_fixture.py tests/fixtures/geo-revisions.json.gz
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


GQ = _load('gq_rec', 'record_geo_grid_quality_fixture.py')
FILTERS = _load('filters_rec', 'record_geo_filters_fixture.py')


def _imported(tmp: Path):
    """The synthetic grid imported twice into one model: (cfg, v1, v2)."""
    import numpy as np
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    d = tmp / 'imported'
    d.mkdir(parents=True)
    cfg = Config(database=d / 'opm.db', file_store=d / 'files')
    db.init_db(cfg.database)
    r1 = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / 'inbox' / 'v1'), name='SynthImported')
    plain = gs.arrays

    def changed():
        coord, zcorn, act, poro, permx, satnum = plain()
        nx, ny, nz = gs.NX, gs.NY, gs.NZ
        act, poro, satnum = act.reshape(nz, ny, nx).copy(), poro.reshape(nz, ny, nx).copy(), \
            satnum.reshape(nz, ny, nx).copy()
        act[1, 2, 3] = 0                                         # cell (4, 3, 2): active in v1 only
        poro[2] += 0.01                                          # layer 3
        satnum[0, 0, 0] = 2                                      # (1, 1, 1): SATNUM 1 -> 2
        return coord, zcorn, act.reshape(-1), poro.reshape(-1), permx, satnum.reshape(-1)
    gs.arrays = changed
    try:
        r2 = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / 'inbox' / 'v2'), name='SynthImported')
    finally:
        gs.arrays = plain
    for r in (r1, r2):
        if not r.get('ok'):
            raise SystemExit(f'Core refused the import: {r}')
    return cfg, int(r1['version_id']), int(r2['version_id'])


def _from_proposal(cfg, app, base: int, patch: dict, why: str) -> int:
    """A version Core builds from the engineer's accepted request (a preview of the patch on base)."""
    from arsnt.geo.proposal_build import build_from_proposal

    def post(path, body):
        st, _, out = app.handle('POST', path, {'host': '', 'x-review-token': 'T'}, json.dumps(body).encode())
        res = json.loads(out)
        if st != 200:
            raise SystemExit(f'{path}: {res}')
        return res
    pid = post('/api/previews', {'base_version_id': base, 'spec_patch': patch})['preview']['preview_id']
    fid = post('/api/comments', {'comment': why, 'anchor': {}})['feedback']['id']
    p = post('/api/requests', {'preview_id': pid, 'feedback_ids': [fid], 'rationale': why})['proposal']
    b = build_from_proposal(cfg, p['id'])
    if not b.get('ok'):
        raise SystemExit(f'Core did not build the proposal: {b}')
    return int(b['version_id'])


def build(tmp: Path) -> dict:
    """{model: (cfg, this version_id, {'base': v1, 'relayered': v3 or None})}."""
    sys.path.insert(0, str(GQ._core_root()))
    from arsnt.geo.review_app import ReviewApp
    cfg_i, i1, i2 = _imported(tmp)
    cfg_b, b1 = GQ.build(tmp / 'gq')['built']
    app = ReviewApp(cfg_b, b1, token='T')
    b2 = _from_proposal(cfg_b, app, b1, {'petro': {'kv_kh': 0.05}}, 'kv/kh 0.05 from the core data')
    b3 = _from_proposal(cfg_b, app, b1, {'layers': [4, 2]}, 'finer layers in the top zone')
    app.con.close()
    return {'imported': (cfg_i, i2, {'base': i1, 'relayered': None}),
            'built': (cfg_b, b2, {'base': b1, 'relayered': b3})}


def check(w, step: str):
    spec = w._current_spec or {}
    if spec.get('fig') != 'revision_compare' or w.viz_stack.currentWidget() is not w.table_page:
        raise SystemExit(f'{step}: Core did not answer the revision comparison ({spec})')


def _base(w, vid: int):
    box = w._arg_widgets['base_version_id']
    box.setCurrentIndex(box.findData(vid))


def drive(w, name: str, meta: dict, versions: dict):
    """The workbench steps the tests replay."""
    if 'revision_compare' not in meta['views']:
        raise SystemExit(f"Core lists no revision comparison: {meta['views']} (agugun/arsnt#524?)")
    w.view_combo.setCurrentText('revision_compare')
    _base(w, versions['base'])
    check(w, f'{name} against v1')
    kw = 'PORO'
    row = next(n for n, r in enumerate(w._table_rows) if r.get('keyword') == kw)
    w._on_geo_table_clicked(row, 0)
    w.open_diff_map_of_row()                                       # PORO against v1, layer 1
    if (w._current_spec or {}).get('fig') != 'diff_map':
        raise SystemExit(f'{name}: no diff map from the row ({w._current_spec})')
    if name == 'imported':
        w._arg_widgets['layer'].setValue(2)                        # cell (4, 3, 2): active in v1 only
        from arsnt.geo import review_views as views
        xs, ys = views.centres(w._recording_data)
        w._on_canvas_clicked('layer', {'x': float(xs[3]), 'y': float(ys[2])})
        w._arg_widgets['layer'].setValue(3)                        # PORO + 0.01 everywhere active
    else:
        w._arg_widgets['kw'].setCurrentText('PERMZ')               # kv/kh: every cell
        w.view_combo.setCurrentText('revision_compare')
        _base(w, versions['relayered'])                            # the layering changed: Core refuses
        if w.viz_stack.currentWidget() is not w.canvas:           # Core's refusal is shown on the canvas
            raise SystemExit('built: Core compared versions whose layering differs')


def record(out: Path):
    from PySide6.QtWidgets import QApplication
    from arsnt.geo.review_app import ReviewApp
    from arsnt_studio.workbench import NativeQCWorkbench
    QApplication.instance() or QApplication([])
    calls = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        for name, (cfg, vid, versions) in build(root).items():
            app = ReviewApp(cfg, vid, token='T')
            w = NativeQCWorkbench()
            w.resize(1300, 860)
            w.show()
            w.set_active(True)
            w._recording_data = app.data(vid)
            w.attach_client(FILTERS.recording_client(app, name, calls), vid)
            drive(w, name, w._meta, versions)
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
    text = json.dumps({'fixture': 'geo-revisions', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
