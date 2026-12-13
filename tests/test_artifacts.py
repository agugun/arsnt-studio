from dataclasses import replace
from pathlib import Path

import pytest

from arsnt_studio.artifacts import inspect_artifact
from arsnt_studio.backend import StudyReader


def test_catalog_reads_only_linked_outputs(artifact_workspace):
    reader = StudyReader(artifact_workspace)
    before = artifact_workspace.database.read_bytes()
    snap = reader.snapshot(1, include_artifacts=True)
    assert [(item.kind, item.reference.split(' · ')[0], item.stale) for item in snap['artifacts']] == [
        ('Model QC', 'fluid SPE1_Oil v1 (ID 101, approved)', True),
        ('Deck', 'Deck #9', False),
        ('Deck', 'Deck #7', True),
        ('Run folder', 'Run #1', True),
        ('Run log', 'Run #1', True),
        ('Run summary', 'Run #1', True),
        ('Study report', 'HTML', True),
    ]
    assert [inspect_artifact(artifact_workspace.file_store, snap['study']['folder'], item)[0]
            for item in snap['artifacts']] == [
        'Stale reference', 'No file recorded', 'Stale reference', 'Stale reference', 'Stale reference', 'Missing',
        'Stale reference',
    ]
    assert artifact_workspace.database.read_bytes() == before


@pytest.mark.parametrize('location', ['https://example.test/report.html', 'file:///tmp/report.html', 'qc/report.html'])
def test_catalog_blocks_nonlocal_references(artifact_workspace, location):
    snap = StudyReader(artifact_workspace).snapshot(1, include_artifacts=True)
    item = replace(snap['artifacts'][0], path=location)
    assert inspect_artifact(artifact_workspace.file_store, snap['study']['folder'], item) == ('Invalid local path', None)


def test_catalog_blocks_symlink_and_other_study(artifact_workspace):
    store = artifact_workspace.file_store
    snap = StudyReader(artifact_workspace).snapshot(1, include_artifacts=True)
    item = snap['artifacts'][-1]
    other = store / 'studies' / 'OTHER' / 'report.html'
    other.parent.mkdir()
    other.write_text('fixture')
    path = Path(item.path)
    path.unlink()
    path.symlink_to(other)
    for recorded in (item, replace(item, path=str(other))):
        assert inspect_artifact(store, snap['study']['folder'], recorded) == ('Outside workspace scope', None)


def test_catalog_detects_changed_registered_file(artifact_workspace):
    store = artifact_workspace.file_store
    snap = StudyReader(artifact_workspace).snapshot(1, include_artifacts=True)
    item = snap['artifacts'][0]
    path = Path(item.path)
    path.write_bytes(b'changed')
    assert inspect_artifact(store, snap['study']['folder'], item, verify_digest=True) == ('File changed', None)
    path.write_bytes(b'changed length')
    assert inspect_artifact(store, snap['study']['folder'], item) == ('File changed', None)


def test_catalog_accepts_registered_import_qc(artifact_workspace):
    store = artifact_workspace.file_store
    snap = StudyReader(artifact_workspace).snapshot(1, include_artifacts=True)
    path = store / 'imports' / 'Imported' / 'coverage.html'
    path.parent.mkdir(parents=True)
    path.write_bytes(b'fixture')
    item = replace(snap['artifacts'][0], path=str(path), stale=False)
    assert inspect_artifact(store, snap['study']['folder'], item, verify_digest=True) == ('Available', path)
