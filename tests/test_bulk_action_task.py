import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from alerta.app import create_app, db, plugins
from alerta.plugins import PluginBase


def import_action_alerts():
    # alerta.tasks needs Celery, which the tests don't install
    with patch('alerta.app.create_celery_app', return_value=SimpleNamespace(task=lambda f: f)), patch.dict(sys.modules):
        sys.modules.pop('alerta.tasks', None)
        from alerta.tasks import action_alerts
    return action_alerts


class CloseDisk(PluginBase):

    def pre_receive(self, alert, **kwargs):
        return alert

    def post_receive(self, alert, **kwargs):
        return

    def status_change(self, alert, status, text, **kwargs):
        return

    def take_action(self, alert, action, text, **kwargs):
        if alert.event == 'DiskFull':
            return alert, 'close', 'closed by plugin'
        return alert


class BulkActionTaskTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.resource = str(uuid4())
        self.action_alerts = import_action_alerts()
        plugins.plugins['close_disk'] = CloseDisk()

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def create_alert(self, event):
        response = self.client.post('/alert', json={'resource': self.resource, 'event': event, 'environment': 'Production',
                                                    'service': ['Web'], 'severity': 'major'})
        self.assertEqual(response.status_code, 201, response.data)
        return json.loads(response.data.decode('utf-8'))['id']

    def status_and_text(self, alert_id):
        alert = json.loads(self.client.get('/alert/' + alert_id).data.decode('utf-8'))['alert']
        return alert['status'], alert['history'][-1]['text']

    def test_plugin_result_stays_with_its_alert(self):
        disk = self.create_alert('DiskFull')
        cpu = self.create_alert('HighCPU')

        with self.app.app_context():
            self.action_alerts([disk, cpu], 'ack', 'bulk ack', None, 'alice')

        self.assertEqual(self.status_and_text(disk), ('closed', 'closed by plugin'))
        self.assertEqual(self.status_and_text(cpu), ('ack', 'bulk ack'))
