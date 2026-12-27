import json
import os
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from alerta.app import create_app, db


class RequireNoteTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'REQUIRE_NOTE_FOR_ACTIONS': ['close']})
        self.client = self.app.test_client()
        self.resource = str(uuid4())
        response = self.client.post('/alert', json={'resource': self.resource, 'event': 'Down', 'environment': 'Production',
                                                    'service': ['Web'], 'severity': 'major'})
        self.assertEqual(response.status_code, 201)
        self.alert_id = json.loads(response.data.decode('utf-8'))['id']

    def tearDown(self):
        db.destroy()

    def get_alert(self):
        return json.loads(self.client.get('/alert/' + self.alert_id).data.decode('utf-8'))['alert']

    def test_config(self):
        self.assertEqual(json.loads(self.client.get('/config').data)['require_note_for_actions'], ['close'])

    def test_close_without_a_note_is_rejected(self):
        for body in ({'action': 'close'}, {'action': 'close', 'text': ''}, {'action': 'close', 'text': '  '}, {'action': 'close', 'text': None}):
            response = self.client.put(f'/alert/{self.alert_id}/action', json=body)
            self.assertEqual(response.status_code, 400, body)
            self.assertEqual(json.loads(response.data)['message'], "a note is required for action 'close'")
        self.assertEqual(self.get_alert()['status'], 'open')

    def test_close_with_a_note(self):
        response = self.client.put(f'/alert/{self.alert_id}/action', json={'action': 'close', 'text': 'fixed disk'})
        self.assertEqual(response.status_code, 200, response.data)
        alert = self.get_alert()
        self.assertEqual((alert['status'], alert['history'][-1]['text']), ('closed', 'fixed disk'))

    def test_other_actions_need_no_note(self):
        response = self.client.put(f'/alert/{self.alert_id}/action', json={'action': 'ack'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.get_alert()['status'], 'ack')

    def test_bulk_close(self):
        task = MagicMock()
        task.delay.return_value.id = 'task-1'
        with patch('alerta.views.bulk.get_action_alerts_task', return_value=task):
            response = self.client.put(f'/_bulk/alerts/action?resource={self.resource}', json={'action': 'close'})
            self.assertEqual(response.status_code, 400, response.data)
            task.delay.assert_not_called()

            response = self.client.put(f'/_bulk/alerts/action?resource={self.resource}', json={'action': 'close', 'text': 'fixed'})
            self.assertEqual(response.status_code, 202, response.data)
            task.delay.assert_called_once_with([self.alert_id], 'close', 'fixed', None, None, customers=[])

    def test_off_by_default(self):
        client = create_app({'TESTING': True, 'AUTH_REQUIRED': False}).test_client()
        self.assertEqual(json.loads(client.get('/config').data)['require_note_for_actions'], [])
        response = client.put(f'/alert/{self.alert_id}/action', json={'action': 'close'})
        self.assertEqual(response.status_code, 200, response.data)

    def test_from_environment(self):
        with patch.dict(os.environ, {'REQUIRE_NOTE_FOR_ACTIONS': 'close,shelve'}):
            app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        self.assertEqual(app.config['REQUIRE_NOTE_FOR_ACTIONS'], ['close', 'shelve'])
