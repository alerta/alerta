import json
import os
import unittest
from unittest.mock import patch

from alerta.app import create_app, db


class TagsOnDuplicateTestCase(unittest.TestCase):

    def setUp(self):
        self.alert = {
            'resource': 'node404',
            'event': 'node_down',
            'environment': 'Production',
            'service': ['Network'],
            'severity': 'major',
            'correlate': ['node_down', 'node_up'],
            'tags': ['A', 'B']
        }

    def tearDown(self):
        db.destroy()

    def create(self, tags_on_duplicate):
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'TAGS_ON_DUPLICATE': tags_on_duplicate})
        self.client = app.test_client()
        alert_id = self.send()['id']
        response = self.client.put(f'/alert/{alert_id}/tag', json={'tags': ['watch:alice']})
        self.assertEqual(response.status_code, 200, response.data)
        return alert_id

    def send(self, **changes):
        response = self.client.post('/alert', json={**self.alert, **changes})
        self.assertEqual(response.status_code, 201, response.data)
        return json.loads(response.data.decode('utf-8'))['alert']

    def test_merge_is_the_default(self):
        app = create_app({'TESTING': True})
        self.assertEqual(app.config['TAGS_ON_DUPLICATE'], 'merge')

    def test_merge(self):
        alert_id = self.create('merge')

        alert = self.send(tags=['B', 'C'])
        self.assertEqual(alert['id'], alert_id)
        self.assertEqual(alert['duplicateCount'], 1)
        self.assertEqual(sorted(alert['tags']), ['A', 'B', 'C', 'watch:alice'])

        alert = self.send(event='node_up', severity='normal', tags=['D'])
        self.assertEqual(alert['id'], alert_id)
        self.assertEqual(sorted(alert['tags']), ['A', 'B', 'C', 'D', 'watch:alice'])

    def test_replace_on_duplicate(self):
        alert_id = self.create('replace')

        alert = self.send(tags=['B', 'C'])
        self.assertEqual(alert['id'], alert_id)
        self.assertEqual(alert['duplicateCount'], 1)
        self.assertEqual(sorted(alert['tags']), ['B', 'C', 'watch:alice'])

        alert = self.send(tags=[])
        self.assertEqual(sorted(alert['tags']), ['watch:alice'])

    def test_replace_on_correlate(self):
        alert_id = self.create('replace')

        alert = self.send(severity='critical', tags=['C'])
        self.assertEqual(alert['id'], alert_id)
        self.assertEqual(alert['duplicateCount'], 0)
        self.assertEqual(sorted(alert['tags']), ['C', 'watch:alice'])

        alert = self.send(event='node_up', severity='normal', tags=['D', 'watch:bob'])
        self.assertEqual(alert['id'], alert_id)
        self.assertEqual(sorted(alert['tags']), ['D', 'watch:alice', 'watch:bob'])

    def test_setting_from_environment(self):
        with patch.dict(os.environ, {'TAGS_ON_DUPLICATE': 'replace'}):
            self.assertEqual(create_app({'TESTING': True}).config['TAGS_ON_DUPLICATE'], 'replace')
        with patch.dict(os.environ, {'TAGS_ON_DUPLICATE': 'overwrite'}):
            with self.assertRaises(RuntimeError):
                create_app({'TESTING': True})
