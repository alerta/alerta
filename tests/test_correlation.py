import json
import unittest
from uuid import uuid4

from flask import g

from alerta.app import create_app, db
from alerta.models.alert import Alert


class CorrelationTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.resource = str(uuid4()).upper()[:8]

    def tearDown(self):
        db.destroy()

    def send(self, event, severity, correlate):
        response = self.client.post('/alert', data=json.dumps({
            'environment': 'Production',
            'resource': self.resource,
            'event': event,
            'severity': severity,
            'correlate': correlate,
            'service': ['Storage']
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.data)
        return json.loads(response.data.decode('utf-8'))['alert']

    def get(self, alert_id):
        response = self.client.get('/alert/' + alert_id)
        self.assertEqual(response.status_code, 200, response.data)
        return json.loads(response.data.decode('utf-8'))['alert']

    def test_correlate_updates_one_row(self):
        # alerta/alerta#2071: both rows matched and were renamed to E1
        e1 = self.send('E1', 'major', [])
        e2 = self.send('E2', 'major', ['E1', 'E2'])
        self.assertNotEqual(e1['id'], e2['id'])

        alert = self.send('E1', 'minor', ['E1', 'E2'])
        self.assertEqual(alert['id'], e1['id'])
        self.assertEqual(alert['severity'], 'minor')
        self.assertEqual(alert['previousSeverity'], 'major')

        sibling = self.get(e2['id'])
        self.assertEqual(sibling['event'], 'E2')
        self.assertEqual(sibling['severity'], 'major')

    def test_previous_severity_comes_from_the_updated_row(self):
        # rows inserted directly, so the sibling comes first in a table scan
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            g.login = 'test'
            for event, severity, correlate in [('Network', 'warning', ['Disk', 'Network']), ('Disk', 'major', [])]:
                Alert(
                    resource=self.resource, event=event, environment='Production',
                    severity=severity, correlate=correlate, service=['Storage']
                ).create()

        alert = self.send('Disk', 'minor', [])
        self.assertEqual(alert['event'], 'Disk')
        self.assertEqual(alert['severity'], 'minor')
        self.assertEqual(alert['previousSeverity'], 'major')
        self.assertEqual(alert['trendIndication'], 'lessSevere')

        response = self.client.get('/alerts?resource=' + self.resource + '&event=Network')
        network = json.loads(response.data.decode('utf-8'))['alerts']
        self.assertEqual(len(network), 1)
        self.assertEqual(network[0]['severity'], 'warning')

    def test_correlate_prefers_live_alert_over_closed(self):
        closed = self.send('E2', 'major', ['E1', 'E2'])
        response = self.client.put('/alert/' + closed['id'] + '/status', data=json.dumps({
            'status': 'closed'
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.data)
        live = self.send('E3', 'major', ['E1', 'E3'])

        alert = self.send('E1', 'major', [])
        self.assertEqual(alert['id'], live['id'])
        self.assertEqual(alert['event'], 'E1')

        untouched = self.get(closed['id'])
        self.assertEqual(untouched['event'], 'E2')
        self.assertEqual(untouched['status'], 'closed')
