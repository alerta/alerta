import datetime
import unittest
from unittest.mock import patch

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class CustomerDisclosureTestCase(unittest.TestCase):

    def setUp(self):
        self.app = self.make_app(CUSTOMER_VIEWS=True)

    def make_app(self, **config):
        app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ALLOW_READONLY': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
            **config
        })
        self.client = app.test_client()

        with app.test_request_context('/'):
            app.preprocess_request()
            keys = {
                'admin': ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin'),
                'alice': ApiKey(user='alice@alpha.example', scopes=[Scope.read, Scope.write], text='alice', customer='AlphaCo'),
                'bob': ApiKey(user='bob@beta.example', scopes=[Scope.read, Scope.write], text='bob', customer='BetaCo'),
                'groups': ApiKey(user='groups@alpha.example', scopes=[Scope.read, Scope.admin_groups], text='groups', customer='AlphaCo'),
            }
            self.headers = {name: {'Authorization': f'Key {key.create().key}'} for name, key in keys.items()}

        self.alerts = {}
        for name, env, svc in (('alice', 'Production', 'alpha-web'), ('bob', 'BetaSecretEnv', 'beta-secret-svc')):
            response = self.client.post('/alert', headers=self.headers[name], json={
                'resource': f'{name}-db', 'event': 'Test', 'environment': env, 'service': [svc], 'severity': 'major'})
            self.assertEqual(response.status_code, 201, response.data)
            self.alerts[name] = response.json['id']
        response = self.client.post('/heartbeat', headers=self.headers['bob'], json={'origin': 'beta-secret-hb', 'timeout': 60})
        self.assertEqual(response.status_code, 201, response.data)
        return app

    def tearDown(self):
        db.destroy()

    def test_anonymous_read_only_sees_no_customer_data(self):
        for url in ('/alerts', '/alerts/count', '/alerts/history', '/alerts/groups', '/alerts/tags', '/heartbeats',
                    '/blackouts', '/environments', '/services', '/alerts/top10/count'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, (url, response.data))
            self.assertNotIn(b'beta', response.data, url)
            self.assertNotIn(b'alice', response.data, url)
        self.assertEqual(self.client.get('/alerts').json['total'], 0)
        self.assertEqual(self.client.get('/alert/' + self.alerts['bob']).status_code, 404)

    def test_anonymous_read_only_without_customer_views_is_unchanged(self):
        db.destroy()
        self.make_app(CUSTOMER_VIEWS=False)
        self.assertEqual(self.client.get('/alerts').json['total'], 2)

    def test_note_update_cannot_move_a_note(self):
        response = self.client.put(f"/alert/{self.alerts['alice']}/note", headers=self.headers['alice'], json={'text': 'alice note'})
        self.assertEqual(response.status_code, 201, response.data)
        note_id = response.json['id']

        response = self.client.put(f"/alert/{self.alerts['alice']}/note/{note_id}", headers=self.headers['alice'], json={
            'text': 'planted', 'alert': self.alerts['bob'], 'customer': 'BetaCo', 'createTime': '2000-01-01T00:00:00.000Z'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json['note']['related']['alert'], self.alerts['alice'])
        self.assertEqual(response.json['note']['customer'], 'AlphaCo')

        response = self.client.get(f"/alert/{self.alerts['bob']}/notes", headers=self.headers['bob'])
        self.assertEqual(response.json['notes'], [])
        response = self.client.get(f"/alert/{self.alerts['alice']}/notes", headers=self.headers['alice'])
        self.assertEqual([n['text'] for n in response.json['notes']], ['planted'])

    def test_environment_and_service_names_are_filtered_by_customer(self):
        response = self.client.get('/environments', headers=self.headers['alice'])
        self.assertEqual([e['environment'] for e in response.json['environments']], ['Production'])
        response = self.client.get('/services', headers=self.headers['alice'])
        self.assertEqual([s['service'] for s in response.json['services']], ['alpha-web'])

        response = self.client.get('/environments', headers=self.headers['admin'])
        self.assertEqual(sorted(e['environment'] for e in response.json['environments']), ['BetaSecretEnv', 'Production'])
        response = self.client.get('/services', headers=self.headers['admin'])
        self.assertEqual(sorted(s['service'] for s in response.json['services']), ['alpha-web', 'beta-secret-svc'])

    def test_groups_and_members_need_admin_groups(self):
        response = self.client.post('/group', headers=self.headers['admin'], json={'name': 'beta-oncall', 'text': 'x'})
        self.assertEqual(response.status_code, 201, response.data)
        group_id = response.json['id']

        for headers in (self.headers['alice'], {}):
            for url in ('/groups', f'/group/{group_id}', f'/group/{group_id}/users'):
                response = self.client.get(url, headers=headers)
                self.assertIn(response.status_code, (401, 403), (url, response.data))
                self.assertNotIn(b'beta-oncall', response.data, url)

        for url in ('/groups', f'/group/{group_id}', f'/group/{group_id}/users'):
            response = self.client.get(url, headers=self.headers['groups'])
            self.assertEqual(response.status_code, 200, (url, response.data))

    def test_group_list_without_customer_views_is_unchanged(self):
        db.destroy()
        self.make_app(CUSTOMER_VIEWS=False)
        response = self.client.post('/group', headers=self.headers['admin'], json={'name': 'oncall', 'text': 'x'})
        self.assertEqual(response.status_code, 201, response.data)
        group_id = response.json['id']
        self.assertEqual(self.client.get('/groups', headers=self.headers['alice']).status_code, 200)
        self.assertEqual(self.client.get(f'/group/{group_id}/users', headers=self.headers['alice']).status_code, 403)

    def test_healthcheck_does_not_name_the_stale_heartbeat(self):
        later = datetime.datetime.utcnow() + datetime.timedelta(hours=1)
        with patch('alerta.management.views.datetime') as mock_datetime:
            mock_datetime.datetime.utcnow.return_value = later
            response = self.client.get('/management/healthcheck')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_data(as_text=True), 'HEARTBEAT_STALE')
