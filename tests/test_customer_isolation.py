import unittest

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class CustomerIsolationTestCase(unittest.TestCase):

    def setUp(self):
        test_config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@alerta.io'],
        }
        self.app = create_app(test_config)
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            self.admin = self.headers(ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write]))
            self.foo = self.headers(ApiKey(user='user@foo.com', scopes=[Scope.read, Scope.write], customer='Foo Corp'))
            self.bar = self.headers(ApiKey(user='user@bar.com', scopes=[Scope.read, Scope.write], customer='Bar Corp'))

    def tearDown(self):
        db.destroy()

    @staticmethod
    def headers(key):
        key.create()
        return {'Authorization': f'Key {key.key}'}

    def test_heartbeat_by_id(self):
        response = self.client.post('/heartbeat', json={'origin': 'foo/1'}, headers=self.foo)
        self.assertEqual(response.status_code, 201)
        heartbeat = response.json['heartbeat']
        self.assertEqual(heartbeat['customer'], 'Foo Corp')

        for heartbeat_id in (heartbeat['id'], heartbeat['id'][:8], '%25', '........'):
            self.assertEqual(self.client.get(f'/heartbeat/{heartbeat_id}', headers=self.bar).status_code, 404)
            self.assertEqual(self.client.delete(f'/heartbeat/{heartbeat_id}', headers=self.bar).status_code, 404)

        self.assertEqual(self.client.get(f"/heartbeat/{heartbeat['id']}", headers=self.foo).status_code, 200)
        self.assertEqual(self.client.get(f"/heartbeat/{heartbeat['id']}", headers=self.admin).status_code, 200)
        self.assertEqual(self.client.delete(f"/heartbeat/{heartbeat['id']}", headers=self.foo).status_code, 200)
        self.assertEqual(self.client.get(f"/heartbeat/{heartbeat['id']}", headers=self.admin).status_code, 404)

    def test_blackout_by_id(self):
        response = self.client.post('/blackout', json={'environment': 'Production'}, headers=self.foo)
        self.assertEqual(response.status_code, 201)
        blackout = response.json['blackout']
        self.assertEqual(blackout['customer'], 'Foo Corp')

        self.assertEqual(self.client.get(f"/blackout/{blackout['id']}", headers=self.bar).status_code, 404)
        self.assertEqual(self.client.delete(f"/blackout/{blackout['id']}", headers=self.bar).status_code, 404)

        self.assertEqual(self.client.get(f"/blackout/{blackout['id']}", headers=self.foo).status_code, 200)
        self.assertEqual(self.client.get(f"/blackout/{blackout['id']}", headers=self.admin).status_code, 200)
        self.assertEqual(self.client.delete(f"/blackout/{blackout['id']}", headers=self.foo).status_code, 200)
        self.assertEqual(self.client.get(f"/blackout/{blackout['id']}", headers=self.admin).status_code, 404)

    def create_alert(self, resource, headers):
        response = self.client.post('/alert', json={
            'resource': resource,
            'event': 'node_down',
            'environment': 'Production',
            'service': ['Web'],
            'severity': 'major',
        }, headers=headers)
        self.assertEqual(response.status_code, 201)
        return response.json['id']

    def get_alert(self, alert_id):
        return self.client.get(f'/alert/{alert_id}', headers=self.admin).json['alert']

    def test_bulk_status_and_attributes(self):
        foo_alert = self.create_alert('foo1', self.foo)
        bar_alert = self.create_alert('bar1', self.bar)

        response = self.client.put('/_bulk/alerts/status', query_string={'customer': 'Foo Corp'}, json={'status': 'closed'}, headers=self.bar)
        self.assertEqual(response.status_code, 404)

        response = self.client.put('/_bulk/alerts/status', json={'status': 'ack'}, headers=self.bar)
        self.assertEqual(response.status_code, 200)
        response = self.client.put('/_bulk/alerts/attributes', json={'attributes': {'owner': 'bar'}}, headers=self.bar)
        self.assertEqual(response.status_code, 200)

        self.assertEqual(self.get_alert(foo_alert)['status'], 'open')
        self.assertNotIn('owner', self.get_alert(foo_alert)['attributes'])
        self.assertEqual(self.get_alert(bar_alert)['status'], 'ack')
        self.assertEqual(self.get_alert(bar_alert)['attributes']['owner'], 'bar')

    def test_bulk_tag_and_delete(self):
        if self.app.config['DATABASE_URL'].startswith('mongodb'):
            self.skipTest('bulk tag, untag and delete call Collection.update() and remove(), which pymongo 4 removed')
        foo_alert = self.create_alert('foo1', self.foo)
        bar_alert = self.create_alert('bar1', self.bar)

        self.assertEqual(self.client.put('/_bulk/alerts/tag', json={'tags': ['bar']}, headers=self.bar).status_code, 200)
        self.assertNotIn('bar', self.get_alert(foo_alert)['tags'])
        self.assertIn('bar', self.get_alert(bar_alert)['tags'])

        response = self.client.put('/_bulk/alerts/untag', query_string={'customer': 'Foo Corp'}, json={'tags': ['bar']}, headers=self.bar)
        self.assertEqual(response.json['count'], 0)

        response = self.client.delete('/_bulk/alerts', headers=self.bar)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['count'], 1)
        self.assertEqual(self.client.get(f'/alert/{foo_alert}', headers=self.admin).status_code, 200)

        self.app.config['DELETE_SCOPES'] = ['delete:alerts']
        self.assertEqual(self.client.delete('/_bulk/alerts', headers=self.admin).status_code, 200)

    def test_bulk_delete_needs_delete_scope(self):
        self.app.config['DELETE_SCOPES'] = ['delete:alerts']
        self.assertEqual(self.client.delete('/_bulk/alerts', headers=self.foo).status_code, 403)

    def test_oembed_counts(self):
        self.create_alert('foo1', self.foo)

        def max_severity(headers):
            response = self.client.get('/oembed', query_string={'url': 'http://localhost/alerts/count?environment=Production', 'title': 'x'}, headers=headers)
            self.assertEqual(response.status_code, 200)
            return response.json['html'].split('"')[1]

        self.assertEqual(max_severity(self.bar), 'alerta-severity-none alerta-div')
        self.assertEqual(max_severity(self.foo), 'alerta-severity-major alerta-div')

    def test_grafana_ok_closes_own_alerts_only(self):
        response = self.client.post('/alert', json={
            'resource': 'foo1',
            'event': 'node_down',
            'environment': 'Production',
            'service': ['Web'],
            'severity': 'major',
            'attributes': {'ruleId': '7'},
        }, headers=self.foo)
        self.assertEqual(response.status_code, 201)
        foo_alert = response.json['id']
        ok = {'ruleId': 7, 'ruleName': 'CPU', 'state': 'ok', 'title': '[OK] CPU'}

        self.client.post('/webhooks/grafana', json=ok, headers=self.bar)
        self.assertEqual(self.get_alert(foo_alert)['status'], 'open')

        self.client.post('/webhooks/grafana', json=ok, headers=self.foo)
        self.assertEqual(self.get_alert(foo_alert)['status'], 'closed')

    def test_ids_are_not_patterns(self):
        response = self.client.post('/heartbeat', json={'origin': 'foo/1'}, headers=self.foo)
        heartbeat_id = response.json['heartbeat']['id']
        alert_id = self.create_alert('foo1', self.foo)

        self.assertEqual(self.client.get(f'/heartbeat/{heartbeat_id[:8]}', headers=self.foo).status_code, 200)
        self.assertEqual(self.client.get(f'/alert/{alert_id[:8]}', headers=self.foo).status_code, 200)
        for wildcard in ('%25', '%25%25', '_' * 8, '.' * 8, '.*'):
            self.assertEqual(self.client.get(f'/heartbeat/{wildcard}', headers=self.foo).status_code, 404, wildcard)
            self.assertEqual(self.client.delete(f'/heartbeat/{wildcard}', headers=self.foo).status_code, 404, wildcard)
            self.assertEqual(self.client.get(f'/alert/{wildcard}', headers=self.foo).status_code, 404, wildcard)
        self.assertEqual(self.client.get(f'/heartbeat/{heartbeat_id}', headers=self.foo).status_code, 200)

    def test_note_must_belong_to_alert(self):
        foo_alert = self.create_alert('foo1', self.foo)
        bar_alert = self.create_alert('bar1', self.bar)
        response = self.client.put(f'/alert/{foo_alert}/note', json={'text': 'foo note'}, headers=self.foo)
        self.assertEqual(response.status_code, 201)
        note_id = response.json['id']

        self.assertEqual(self.client.put(f'/alert/{bar_alert}/note/{note_id}', json={'text': 'changed'}, headers=self.bar).status_code, 404)
        self.assertEqual(self.client.delete(f'/alert/{bar_alert}/note/{note_id}', headers=self.bar).status_code, 404)

        notes = self.client.get(f'/alert/{foo_alert}/notes', headers=self.foo).json['notes']
        self.assertEqual([n['text'] for n in notes], ['foo note'])
        self.assertEqual(self.client.put(f'/alert/{foo_alert}/note/{note_id}', json={'text': 'edited'}, headers=self.foo).status_code, 200)
        self.assertEqual(self.client.delete(f'/alert/{foo_alert}/note/{note_id}', headers=self.foo).status_code, 200)

    def test_blackout_update_is_scoped(self):
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            bar_blackouts_admin = self.headers(ApiKey(user='ops@bar.com', scopes=[Scope.read, Scope.write, Scope.admin_blackouts], customer='Bar Corp'))
        response = self.client.post('/blackout', json={'environment': 'Production'}, headers=self.foo)
        blackout_id = response.json['blackout']['id']

        response = self.client.put(f'/blackout/{blackout_id}', json={'text': 'changed'}, headers=bar_blackouts_admin)
        self.assertEqual(response.status_code, 404)

        self.assertEqual(self.client.put(f'/blackout/{blackout_id}', json={'text': 'by foo'}, headers=self.foo).status_code, 200)
        self.assertEqual(self.client.put(f'/blackout/{blackout_id}', json={'text': 'by admin'}, headers=self.admin).status_code, 200)

    def test_blackout_update_keeps_customer(self):
        response = self.client.post('/blackout', json={'environment': 'Production', 'customer': 'Foo Corp'}, headers=self.admin)
        self.assertEqual(response.status_code, 201)
        blackout_id = response.json['blackout']['id']

        response = self.client.put(f'/blackout/{blackout_id}', json={'text': 'by admin'}, headers=self.admin)
        self.assertEqual(response.json['blackout']['customer'], 'Foo Corp')
        response = self.client.put(f'/blackout/{blackout_id}', json={'text': 'by foo'}, headers=self.foo)
        self.assertEqual(response.json['blackout']['customer'], 'Foo Corp')

        response = self.client.put(f'/blackout/{blackout_id}', json={'customer': None}, headers=self.admin)
        self.assertIsNone(response.json['blackout']['customer'])
