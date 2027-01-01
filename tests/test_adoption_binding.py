"""Stdlib tests for exact Studio adoption binding. No Core writes or Qt needed."""
import json
import unittest
from copy import deepcopy

from arsnt_studio.adoption import Target, bind, candidate, parse_result


def fixture():
    row = dict(component='fluid', status='accepted',
               adopted=dict(version_id=101, task_status='done'),
               latest=dict(version_id=102, status='approved'),
               latest_approved=dict(version_id=102, status='approved'))
    data = dict(study='SPE1', components=[row])
    board = dict(study=dict(id=5, name='SPE1'),
                 tasks=[dict(task='fluid', status='done', result_json='{"version_id":101}')])
    return data, row, board


class TestAdoptionBinding(unittest.TestCase):
    def test_bound_command(self):
        t = bind(*fixture())
        self.assertEqual(t, Target(5, 'SPE1', 'fluid', 101, 102, 'done'))
        self.assertEqual(t.args('/config'), ['--config', '/config', 'study', 'adopt', 'SPE1', 'fluid', '102',
                         '--json', '--expected-study-id', '5', '--expected-adopted-version', '101',
                         '--expected-task-status', 'done'])
        self.assertIn('101', t.confirmation())
        self.assertIn('102', t.confirmation())
        self.assertIn('Historical cases', t.confirmation())

    def test_no_first_adoption_draft_same_baseline_or_missing_state(self):
        for update in (dict(adopted=None), dict(adopted=dict(version_id=101)),
                       dict(adopted=dict(version_id=102, task_status='done')),
                       dict(adopted=dict(version_id=True, task_status='done')),
                       dict(latest=dict(version_id=102, status='draft')),
                       dict(latest_approved=dict(version_id=103, status='approved')),
                       dict(status='ready_for_review'), dict(component='reservoir')):
            with self.subTest(update=update):
                _, row, _ = fixture()
                row.update(update)
                self.assertIsNone(candidate(row))

    def test_board_changes_refuse(self):
        for change in ('name', 'id', 'version', 'state', 'invalid_result', 'selection'):
            with self.subTest(change=change):
                data, row, board = fixture()
                if change == 'name':
                    board['study']['name'] = 'Other'
                elif change == 'id':
                    board['study']['id'] = None
                elif change == 'version':
                    board['tasks'][0]['result_json'] = '{"version_id":103}'
                elif change == 'state':
                    board['tasks'][0]['status'] = 'ready'
                elif change == 'invalid_result':
                    board['tasks'][0]['result_json'] = '[]'
                else:
                    row = deepcopy(row)
                    row['latest']['version_id'] = 105
                    row['latest_approved']['version_id'] = 105
                self.assertIsNone(bind(data, row, board))

    def test_reopened_baseline_can_be_bound(self):
        data, row, board = fixture()
        for state in ('ready', 'in_progress'):
            row['adopted']['task_status'] = board['tasks'][0]['status'] = state
            self.assertEqual(bind(data, row, board).state, state)

    def test_result_exact_identity(self):
        t = bind(*fixture())
        payload = dict(schema=dict(name='arsnt.study_adoption', version=1), study='SPE1', kind='fluid',
                       adopted=dict(version_id=102), waiting_again=['deck', 'run'])
        self.assertEqual(parse_result(json.dumps(payload), t), ['deck', 'run'])
        for update in (dict(study='Other'), dict(kind='geo'), dict(adopted=dict(version_id=103)),
                       dict(waiting_again=None), dict(schema={}), dict(waiting_again=[1])):
            with self.subTest(update=update):
                with self.assertRaises(ValueError):
                    parse_result(json.dumps({**payload, **update}), t)
        with self.assertRaises(ValueError):
            parse_result('not JSON', t)

    def test_invalid_manual_target_refuses(self):
        with self.assertRaises(ValueError):
            Target(5, 'SPE1', 'fluid', 101, 101, 'done').args('/config')


if __name__ == '__main__':
    unittest.main()
