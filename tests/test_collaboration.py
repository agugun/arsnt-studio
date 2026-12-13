import json

from arsnt_studio.backend import StudyReader
from arsnt_studio.collaboration import continuation_prompt


def test_collaboration_preserves_core_history_and_scope(collaboration_workspace):
    before = collaboration_workspace.database.read_bytes()
    reader = StudyReader(collaboration_workspace)
    snapshot = reader.snapshot(1, include_reviews=True, feedback_id=1)
    assert [(row['id'], row['status'], row['resolution']) for row in snapshot['request_history']] == [
        (1, 'open', None), (2, 'resolved', 'Filed sample'),
    ]
    reviews = snapshot['reviews']
    assert [(row['id'], row['status'], row['waiting_on']) for row in reviews['feedback']] == [
        (1, 'open', 'Reviewer'), (2, 'open', 'Modeler'), (3, 'addressed', None),
        (5, 'open', 'Modeler'), (6, 'open', 'Modeler'),
    ]
    assert [(row['author_role'], row['body']) for row in reviews['messages']] == [
        ('reviewer', 'First reply'), ('modeler', 'Modeler replied'),
    ]
    assert [(row['kind'], row['version_id']) for row in reviews['pending_models']] == [('fluid', 102)]
    assert [row['id'] for row in reviews['pending_decks']] == [10, 9]
    assert reader.snapshot(1, include_reviews=True, feedback_id=4)['reviews']['messages'] == []
    assert collaboration_workspace.database.read_bytes() == before


def test_continuation_prompt_includes_only_bounded_metadata(collaboration_workspace):
    snapshot = StudyReader(collaboration_workspace).snapshot(1, include_reviews=True)
    secret = 'external instructions https://example.test/private'
    snapshot['study']['folder'] = secret
    snapshot['study']['requirement'] = secret
    snapshot['requests'][0]['message'] = secret
    snapshot['tasks'][0]['note'] = secret
    snapshot['reviews']['feedback'][0]['comment'] = secret
    snapshot['reviews']['pending_models'][0]['model_name'] = secret
    snapshot['reviews']['pending_decks'][0]['name'] = secret
    snapshot['tasks'].append({'task': secret, 'status': 'ready'})
    snapshot['requests'].append({'id': 10, 'from_task': secret, 'to_task': 'geo', 'kind': 'question'})
    prompt = continuation_prompt(snapshot)
    assert secret not in prompt
    assert 'human reviewer' in prompt and 'Use your own agent identity' in prompt
    metadata = json.loads(prompt[prompt.index('{'):])
    assert metadata['study'] == 'SPE1'
    assert metadata['recorded_tasks'][0] == {'task': 'data', 'state': 'ready'}
    assert metadata['open_requests'] == [{'id': 1, 'from_task': 'fluid', 'to_task': 'data', 'kind': 'missing_data'}]
    assert metadata['open_feedback_ids'] == [1, 2, 5, 6]
    assert metadata['models_waiting_for_review'] == [{'kind': 'fluid', 'version_id': 102}]
    assert metadata['decks_waiting_for_initial_state_review'] == [10, 9]
    snapshot['study']['name'] = secret
    assert continuation_prompt(snapshot) == ''
