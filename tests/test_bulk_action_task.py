import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from alerta.app import create_app, db, plugins
from alerta.models.enums import Scope
from alerta.models.key import ApiKey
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


class BulkActionTaskCustomerTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
        })
        self.client = self.app.test_client()
        self.action_alerts = import_action_alerts()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            keys = {
                'admin': ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin'),
                'alice': ApiKey(user='alice@alpha.example', scopes=[Scope.read, Scope.write], text='alice', customer='AlphaCo'),
                'bob': ApiKey(user='bob@beta.example', scopes=[Scope.read, Scope.write], text='bob', customer='BetaCo'),
            }
            self.headers = {name: {'Authorization': f'Key {key.create().key}'} for name, key in keys.items()}

    def tearDown(self):
        db.destroy()

    def create_alert(self, who, resource, **kwargs):
        response = self.client.post('/alert', headers=self.headers[who], json={
            'resource': resource, 'event': 'Test', 'environment': 'Production', 'service': ['Web'], 'severity': 'major', **kwargs
        })
        self.assertEqual(response.status_code, 201, response.data)
        return response.json['id']

    def statuses(self, resource):
        alerts = self.client.get(f'/alerts?resource=~{resource}', headers=self.headers['admin']).json['alerts']
        return {a['id']: a['status'] for a in alerts}

    def test_view_queues_callers_customers(self):
        bob = [self.create_alert('bob', f'bob-{n}') for n in range(4)]
        alice = [self.create_alert('alice', f'alice-{c}', id=c) for c in '0123456789abcdef']

        queued = []
        task = SimpleNamespace(delay=lambda *args, **kwargs: queued.append((args, kwargs)) or SimpleNamespace(id='task-1'))
        with patch('alerta.views.bulk.get_action_alerts_task', return_value=task):
            response = self.client.put('/_bulk/alerts/action?resource=~alice', headers=self.headers['alice'], json={'action': 'close', 'text': 'bulk'})
        self.assertEqual(response.status_code, 202, response.data)
        (args, kwargs), = queued
        self.assertEqual(sorted(args[0]), sorted(alice))
        self.assertEqual(kwargs['customers'], ['AlphaCo'])

        with self.app.app_context():
            self.action_alerts(*args, **kwargs)

        self.assertEqual(set(self.statuses('bob').values()), {'open'}, bob)
        self.assertEqual(set(self.statuses('alice').values()), {'closed'})

    def test_task_stays_within_customers(self):
        bob = self.create_alert('bob', 'bob-1')
        with self.app.app_context():
            self.action_alerts([bob, bob[:8]], 'close', 'bulk', None, 'alice@alpha.example', customers=['AlphaCo'])
        self.assertEqual(self.statuses('bob'), {bob: 'open'})

    def test_task_queued_without_customers_still_runs(self):
        alice = self.create_alert('alice', 'alice-1')
        with self.app.app_context():
            self.action_alerts([alice], 'ack', 'bulk', None, 'alice@alpha.example')
        self.assertEqual(self.statuses('alice'), {alice: 'ack'})
