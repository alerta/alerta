import json
import unittest

from alerta.app import create_app, db, plugins
from alerta.plugins import PluginBase


class InvestigatingIsAck(PluginBase):

    def pre_receive(self, alert, **kwargs):
        return alert

    def post_receive(self, alert, **kwargs):
        return

    def status_change(self, alert, status, text, **kwargs):
        if status == 'investigating':
            return alert, 'ack', f'{alert.resource} investigating: {text}'


class StatusPluginMappingTestCase(unittest.TestCase):

    def setUp(self):
        plugins.plugins.clear()
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'PLUGINS': []})
        self.client = self.app.test_client()
        plugins.plugins['investigating'] = InvestigatingIsAck()

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def test_plugin_can_map_a_custom_status(self):
        ids = []
        for resource in ('web01', 'web02'):
            response = self.client.post('/alert', json={'resource': resource, 'event': 'Down', 'environment': 'Production',
                                                        'service': ['Web'], 'severity': 'major'})
            self.assertEqual(response.status_code, 201)
            ids.append(json.loads(response.data.decode('utf-8'))['id'])

        response = self.client.put(f'/alert/{ids[0]}/status', json={'status': 'investigating', 'text': 'disk'})
        self.assertEqual(response.status_code, 200, response.data)
        alert = json.loads(self.client.get('/alert/' + ids[0]).data.decode('utf-8'))['alert']
        self.assertEqual((alert['status'], alert['history'][-1]['text']), ('ack', 'web01 investigating: disk'))

        response = self.client.put('/_bulk/alerts/status?environment=Production', json={'status': 'investigating', 'text': 'net'})
        self.assertEqual(response.status_code, 200, response.data)
        for alert_id, resource in zip(ids, ('web01', 'web02')):
            alert = json.loads(self.client.get('/alert/' + alert_id).data.decode('utf-8'))['alert']
            self.assertEqual((alert['status'], alert['history'][-1]['text']), ('ack', f'{resource} investigating: net'))
