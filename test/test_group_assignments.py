import json
from unittest.mock import patch

from redminelib.exceptions import ForbiddenError
from tornado.testing import AsyncHTTPTestCase

from app import make_app


class TestGroupAssignments(AsyncHTTPTestCase):
    def get_app(self):
        return make_app()

    def collect(self, user, issues, mine=None, relations=()):
        def request(method, url, params):
            if url.endswith(('/users/current.json', '/users/1.json')):
                if params.get('include') != 'groups':
                    return {'user': {k: v for k, v in user.items() if k != 'groups'}}
                return {'user': user}
            if url.endswith('/relations.json'):
                return {'relations': [r for r in relations if r['issue_id'] == params['issue_id']]}
            self.assertTrue(url.endswith('/issues.json'), url)
            self.assertEqual(params['status_id'], 'open')
            if params.get('assigned_to_id') == 'me':
                self.assertIsNotNone(mine)
                if isinstance(mine, Exception):
                    raise mine
                return {'issues': mine}
            return {'issues': issues}

        with patch('redminelib.engines.BaseEngine.request', side_effect=request):
            response = self.fetch('/v0/redmine/actionables?url=https://redmine.example&apikey=test')
        self.assertEqual(response.code, 200)
        return json.loads(response.body)

    def test_hidden_groups_include_group_assignments(self):
        direct = {'id': 10, 'assigned_to': {'id': 1, 'name': 'Alice'}, 'relations': []}
        team = {'id': 11, 'assigned_to': {'id': 2, 'name': 'Team'}, 'relations': []}
        other = {'id': 12, 'assigned_to': {'id': 3, 'name': 'Bob'}, 'relations': []}
        unassigned = {'id': 13, 'relations': []}

        result = self.collect({'id': 1}, [direct, team, other, unassigned], [direct, team])

        self.assertEqual(result['actionable'], [10, 11, 13])
        self.assertEqual(result['groups'], {'2': {'group_local_id': 2, 'name': 'Team'}})
        self.assertEqual(result['issues']['11']['assigned_to'], 2)

    def test_group_issue_can_be_blocked_by_another_users_issue(self):
        team = {'id': 11, 'assigned_to': {'id': 2, 'name': 'Team'}}
        other = {'id': 12, 'assigned_to': {'id': 3, 'name': 'Bob'}}
        blocks = {'id': 20, 'relation_type': 'blocks', 'issue_id': 12, 'issue_to_id': 11}

        result = self.collect({'id': 1, 'groups': []}, [team, other], [team], [blocks])

        self.assertEqual(result['actionable'], [])
        self.assertEqual(result['blocked'], [11])
        self.assertEqual(result['issues']['11']['blocked_by'], [12])
        self.assertNotIn('12', result['issues'])

    def test_visible_memberships_keep_groups_without_issues(self):
        groups = [{'id': 2, 'name': 'Team'}, {'id': 3, 'name': 'Other team'}]
        issue = {'id': 11, 'assigned_to': groups[0]}

        result = self.collect({'id': 1, 'admin': True, 'groups': groups}, [issue])

        self.assertEqual(result['actionable'], [11])
        self.assertEqual(set(result['groups']), {'2', '3'})
        self.assertEqual(result['notes'], [])

    def test_admin_without_groups_needs_no_fallback(self):
        other = {'id': 12, 'assigned_to': {'id': 3, 'name': 'Bob'}}

        result = self.collect({'id': 1, 'admin': True, 'groups': []}, [other])

        self.assertEqual(result['actionable'], [])
        self.assertEqual(result['notes'], [])

    def test_forbidden_filter_keeps_direct_assignments_with_a_warning(self):
        direct = {'id': 10, 'assigned_to': {'id': 1, 'name': 'Alice'}}
        other = {'id': 12, 'assigned_to': {'id': 3, 'name': 'Bob'}}

        result = self.collect({'id': 1}, [direct, other], ForbiddenError())

        self.assertEqual(result['actionable'], [10])
        self.assertEqual(result['groups'], {})
        self.assertTrue(result['notes'])
