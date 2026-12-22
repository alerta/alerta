import json
import unittest
from uuid import uuid4

from alerta.app import create_app, db


class BulkTestCase(unittest.TestCase):

    def setUp(self):

        test_config = {
            'TESTING': True,
            'AUTH_REQUIRED': False
        }
        self.app = create_app(test_config)
        self.client = self.app.test_client()

        self.headers = {
            'Content-type': 'application/json'
        }

        self.prod_ids = [self._create_alert(str(uuid4()), 'Production') for _ in range(2)]
        self.dev_id = self._create_alert(str(uuid4()), 'Development')

    def tearDown(self):
        db.destroy()

    def _create_alert(self, resource, environment):
        alert = {
            'event': 'node_down',
            'resource': resource,
            'environment': environment,
            'service': ['Network'],
            'severity': 'major',
            'tags': ['foo', 'bar']
        }
        response = self.client.post('/alert', data=json.dumps(alert), headers=self.headers)
        self.assertEqual(response.status_code, 201)
        return json.loads(response.data.decode('utf-8'))['id']

    def _get_tags(self, alert_id):
        response = self.client.get('/alert/' + alert_id)
        self.assertEqual(response.status_code, 200)
        return sorted(json.loads(response.data.decode('utf-8'))['alert']['tags'])

    def test_bulk_tag(self):

        response = self.client.put('/_bulk/alerts/tag?environment=Production',
                                   data=json.dumps({'tags': ['baz']}), headers=self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['count'], 2)

        for alert_id in self.prod_ids:
            self.assertEqual(self._get_tags(alert_id), ['bar', 'baz', 'foo'])
        self.assertEqual(self._get_tags(self.dev_id), ['bar', 'foo'])

    def test_bulk_untag(self):

        response = self.client.put('/_bulk/alerts/untag?environment=Production',
                                   data=json.dumps({'tags': ['foo']}), headers=self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['count'], 2)

        for alert_id in self.prod_ids:
            self.assertEqual(self._get_tags(alert_id), ['bar'])
        self.assertEqual(self._get_tags(self.dev_id), ['bar', 'foo'])

    def test_bulk_delete(self):

        response = self.client.delete('/_bulk/alerts?environment=Production', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['count'], 2)

        for alert_id in self.prod_ids:
            response = self.client.get('/alert/' + alert_id)
            self.assertEqual(response.status_code, 404)
        response = self.client.get('/alert/' + self.dev_id)
        self.assertEqual(response.status_code, 200)

    def _get_alert(self, alert_id):
        response = self.client.get('/alert/' + alert_id)
        self.assertEqual(response.status_code, 200)
        return json.loads(response.data.decode('utf-8'))['alert']

    def test_bulk_status(self):

        response = self.client.put('/_bulk/alerts/status?environment=Production',
                                   json={'status': 'ack', 'text': 'bulk ack'}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(data['count'], 2)
        self.assertCountEqual(data['updated'], self.prod_ids)

        for alert_id in self.prod_ids:
            alert = self._get_alert(alert_id)
            self.assertEqual(alert['status'], 'ack')
            self.assertEqual((alert['history'][-1]['type'], alert['history'][-1]['text']), ('status', 'bulk ack'))
        self.assertEqual(self._get_alert(self.dev_id)['status'], 'open')

        response = self.client.put('/_bulk/alerts/status?environment=Staging', json={'status': 'ack'}, headers=self.headers)
        self.assertEqual(response.status_code, 404)

    def test_bulk_attributes(self):

        response = self.client.put('/_bulk/alerts/attributes?environment=Production',
                                   json={'attributes': {'ticket': 'T-1'}}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(json.loads(response.data.decode('utf-8'))['count'], 2)

        for alert_id in self.prod_ids:
            self.assertEqual(self._get_alert(alert_id)['attributes']['ticket'], 'T-1')
        self.assertNotIn('ticket', self._get_alert(self.dev_id)['attributes'])

    def test_unknown_status_is_rejected(self):

        response = self.client.put(f'/alert/{self.dev_id}/status', json={'status': 'bogus'}, headers=self.headers)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("invalid status 'bogus'", json.loads(response.data.decode('utf-8'))['message'])

        response = self.client.put('/_bulk/alerts/status?environment=Production', json={'status': 'bogus'}, headers=self.headers)
        self.assertEqual(response.status_code, 400, response.data)

        for alert_id in self.prod_ids + [self.dev_id]:
            self.assertEqual(self._get_alert(alert_id)['status'], 'open')
