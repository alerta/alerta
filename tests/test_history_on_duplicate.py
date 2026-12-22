import json
import os
import unittest
from unittest.mock import patch

from alerta.app import create_app, db, plugins


class HistoryOnDuplicateTestCase(unittest.TestCase):

    def setUp(self):
        self.alert = {
            'resource': 'web01',
            'event': 'HighLoad',
            'environment': 'Production',
            'service': ['Web'],
            'severity': 'major',
            'value': '95%',
            'text': 'load is high'
        }

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def send(self, history_on_duplicate, alerts):
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'HISTORY_ON_DUPLICATE': history_on_duplicate})
        client = app.test_client()
        for i, changes in enumerate(alerts):
            alert = {**self.alert, 'createTime': f'2026-01-01T00:00:0{i}.000Z', **changes}
            response = client.post('/alert', json=alert)
            self.assertEqual(response.status_code, 201, response.data)
        alert = json.loads(response.data.decode('utf-8'))['alert']
        return alert, [(h['type'], h['value'], h['text'], h['updateTime']) for h in alert['history']]

    def test_off_by_default(self):
        self.assertFalse(create_app({'TESTING': True}).config['HISTORY_ON_DUPLICATE'])

        alert, history = self.send(False, [{}, {}, {}])
        self.assertEqual(alert['duplicateCount'], 2)
        self.assertEqual([h[0] for h in history], ['new'])

    def test_every_duplicate_is_logged(self):
        alert, history = self.send(True, [{}, {'text': 'still high'}, {}])
        self.assertEqual(alert['duplicateCount'], 2)
        self.assertEqual(history, [
            ('new', '95%', 'load is high', '2026-01-01T00:00:00.000Z'),
            ('duplicate', '95%', 'still high', '2026-01-01T00:00:01.000Z'),
            ('duplicate', '95%', 'load is high', '2026-01-01T00:00:02.000Z'),
        ])

    def test_value_and_status_changes_keep_their_type(self):
        alert, history = self.send(True, [{}, {'value': '97%'}, {'value': '97%'}, {'value': '95%'}])
        self.assertEqual([h[0] for h in history], ['new', 'value', 'duplicate', 'value'])

    def test_setting_from_environment(self):
        with patch.dict(os.environ, {'HISTORY_ON_DUPLICATE': 'true'}):
            self.assertTrue(create_app({'TESTING': True}).config['HISTORY_ON_DUPLICATE'])
