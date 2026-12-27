import os
import unittest
from unittest.mock import patch

from alerta.app import create_app, db, plugins
from alerta.plugins import PluginBase


class Recorder(PluginBase):

    def __init__(self):
        self.pre, self.post = [], []
        super().__init__()

    def pre_receive(self, alert, **kwargs):
        self.pre.append(alert.status)
        return alert

    def post_receive(self, alert, **kwargs):
        self.post.append(alert.status)

    def status_change(self, alert, status, text, **kwargs):
        return


class SuppressedStatusTestCase(unittest.TestCase):

    def setUp(self):
        env = patch.dict(os.environ, {'NOTIFICATION_BLACKOUT': 'True', 'ALLOWED_ENVIRONMENTS': 'Production,Development'})
        env.start()
        self.addCleanup(env.stop)
        plugins.plugins.clear()
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': False,
            'PLUGINS': ['reject', 'blackout'],
            'ALLOWED_ENVIRONMENTS': ['Production', 'Development'],
            'NOTIFICATION_BLACKOUT': True,
        })
        self.client = self.app.test_client()
        self.recorder = Recorder()
        plugins.plugins['recorder'] = self.recorder

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    @staticmethod
    def alert(**kwargs):
        return {'resource': 'web01', 'event': 'node_down', 'environment': 'Production', 'service': ['Web'], 'severity': 'major', **kwargs}

    def test_client_blackout_status_does_not_skip_reject_policy(self):
        response = self.client.post('/alert', json=self.alert(environment='Corp-Internal', status='blackout'))
        self.assertEqual(response.status_code, 403, response.json)
        self.assertIn('[POLICY] Alert environment does not match', response.json['message'])

        response = self.client.post('/alert', json=self.alert(service=[], status='blackout'))
        self.assertEqual(response.status_code, 403, response.json)
        self.assertIn('[POLICY] Alert must define a service', response.json['message'])

        self.assertEqual(self.client.get('/alerts').json['total'], 0)

    def test_client_blackout_status_reset_to_default(self):
        response = self.client.post('/alert', json=self.alert(status='blackout'))
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json['alert']['status'], 'open')
        self.assertEqual(self.recorder.pre, ['open'])
        self.assertEqual(self.recorder.post, ['open'])

    def test_other_client_status_kept(self):
        response = self.client.post('/alert', json=self.alert(status='ack'))
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json['alert']['status'], 'ack')

    def test_blackout_plugin_still_skips_remaining_plugins(self):
        response = self.client.post('/blackout', json={'environment': 'Production', 'service': ['Web']})
        self.assertEqual(response.status_code, 201, response.json)

        response = self.client.post('/alert', json=self.alert())
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json['alert']['status'], 'blackout')
        self.assertEqual(self.recorder.pre, [])
        self.assertEqual(self.recorder.post, [])


class SuppressedStatusIsaTestCase(unittest.TestCase):

    def setUp(self):
        env = patch.dict(os.environ, {'ALLOWED_ENVIRONMENTS': 'Production,Development'})
        env.start()
        self.addCleanup(env.stop)
        plugins.plugins.clear()
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': False,
            'ALARM_MODEL': 'ISA_18_2',
            'PLUGINS': ['reject'],
            'ALLOWED_ENVIRONMENTS': ['Production', 'Development'],
        })
        self.client = self.app.test_client()

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def test_client_out_of_service_status_does_not_skip_reject_policy(self):
        alert = {'resource': 'web01', 'event': 'node_down', 'environment': 'Corp-Internal', 'service': ['Web'],
                 'severity': 'High', 'status': 'OOSRV'}
        response = self.client.post('/alert', json=alert)
        self.assertEqual(response.status_code, 403, response.json)

        response = self.client.post('/alert', json={**alert, 'environment': 'Production'})
        self.assertEqual(response.status_code, 201, response.json)
        self.assertNotEqual(response.json['alert']['status'], 'OOSRV')
