import json
import os
import unittest
from unittest.mock import patch

from alerta.app import create_app, db, plugins


class PrometheusTextTestCase(unittest.TestCase):

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def text(self, annotations, **config):
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, **config})
        payload = {
            'alerts': [{
                'status': 'firing',
                'labels': {'alertname': 'DiskFull', 'instance': 'db01', 'severity': 'major', 'service': 'Database'},
                'annotations': annotations,
                'startsAt': '2026-01-01T00:00:00Z',
                'endsAt': '0001-01-01T00:00:00Z'
            }]
        }
        response = app.test_client().post('/webhooks/prometheus', json=payload)
        self.assertEqual(response.status_code, 201, response.data)
        alert = json.loads(response.data.decode('utf-8'))['alert']
        db.destroy()
        return alert['text'], alert['attributes']

    def test_default_order(self):
        both = {'summary': 'disk full', 'description': 'disk /var on db01 is 99% full'}
        self.assertEqual(self.text(both)[0], 'disk /var on db01 is 99% full')
        self.assertEqual(self.text({'summary': 'disk full'})[0], 'disk full')
        self.assertEqual(self.text({})[0], 'MAJOR: db01 is DiskFull')

    def test_configured_order(self):
        annotations = {'summary': 'disk full', 'description': 'disk /var is 99% full', 'message': 'db01 /var full'}

        text, attributes = self.text(annotations, PROMETHEUS_TEXT_ANNOTATIONS=['summary', 'description'])
        self.assertEqual(text, 'disk full')
        self.assertNotIn('description', attributes)

        text, attributes = self.text(annotations, PROMETHEUS_TEXT_ANNOTATIONS=['message'])
        self.assertEqual(text, 'db01 /var full')
        self.assertNotIn('message', attributes)
        self.assertEqual(attributes['summary'], 'disk full')

    def test_setting_from_environment(self):
        with patch.dict(os.environ, {'PROMETHEUS_TEXT_ANNOTATIONS': 'summary, description'}):
            self.assertEqual(self.text({'description': 'disk /var is 99% full'})[0], 'disk /var is 99% full')
            self.assertEqual(self.text({'summary': 'disk full', 'description': 'disk /var is 99% full'})[0], 'disk full')
