"""Generate the synthetic JSON fixture from Core PR #581 in a disposable workspace.

Run from a Core source checkout on the exact reviewed head (see handover):
PYTHONPATH=. python /path/to/Studio/tests/fixtures/generate-fluid-review-fixture.py
"""
from contextlib import closing
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from arsnt.core import db
from arsnt.core.config import Config
from arsnt.fluid.review_transport import read_review_summary, read_review_evidence
from arsnt.validators.fluid_review_inventory import SCOPES
from tests.test_fluid_qc_dataset import populate, version
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_lab_policy_preview import raw_for

with TemporaryDirectory() as tmp:
    path = Path(tmp)
    cfg = Config(database=path / 'synthetic.db', file_store=path / 'files')
    db.init_db(cfg.database)
    with closing(db.connect(cfg.database)) as con:
        vid = version(con)
        populate(con, vid)
        _notebook(con, cfg, vid, raw_for(vid))
    summary = read_review_summary(cfg, vid, 'studio-fixture-review')
    evidence = [read_review_evidence(cfg, vid, 'studio-fixture-review', spec.scope,
                                     summary['inventory_sha256']) for spec in SCOPES]
    raw = json.dumps({'summary': summary, 'evidence': evidence}, sort_keys=True,
                     ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode('ascii')
    assert str(path).encode() not in raw
    Path(__file__).with_name('fluid-review-v1-synthetic.json.gz').write_bytes(gzip.compress(raw, mtime=0))
