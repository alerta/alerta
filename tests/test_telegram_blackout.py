import unittest

from alerta.app import create_app, db
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


def callback(data):
    return {
        'callback_query': {
            'id': '1',
            'from': {'id': 1, 'first_name': 'Ann', 'last_name': 'Acme'},
            'message': {'message_id': 1, 'chat': {'id': 1}, 'text': ''},
            'data': data
        }
    }


class TelegramBlackoutTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': ['blackout'],
        })
        self.client = self.app.test_client()

        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            keys = {
                'admin': ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='admin'),
                'acme': ApiKey(user='ann@acme.com', scopes=[Scope.read, Scope.write_webhooks], text='acme', customer='Acme'),
            }
            self.headers = {name: {'Authorization': f'Key {key.create().key}'} for name, key in keys.items()}

    def tearDown(self):
        db.destroy()

    def send_alert(self, customer):
        return self.client.post('/alert', headers=self.headers['admin'], json={
            'environment': 'Production', 'resource': 'db01', 'event': 'DiskFull', 'service': ['Database'],
            'severity': 'major', 'customer': customer
        })

    def test_blackout_gets_the_alert_customer(self):
        alert_id = self.send_alert('Acme').json['id']

        response = self.client.post('/blackout', headers=self.headers['acme'], json={'environment': 'Production'})
        self.assertEqual(response.status_code, 403)

        response = self.client.post('/webhooks/telegram', headers=self.headers['acme'], json=callback(f'/blackout {alert_id}'))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json['status'], 'ok')

        blackouts = self.client.get('/blackouts', headers=self.headers['admin']).json['blackouts']
        self.assertEqual([(b['customer'], b['user'], b['resource'], b['event']) for b in blackouts],
                         [('Acme', 'ann@acme.com', 'db01', 'DiskFull')])

        self.assertEqual(self.send_alert('Globex').status_code, 201)
        self.assertEqual(self.send_alert('Acme').status_code, 202)

    def test_blackout_for_unknown_alert(self):
        response = self.client.post('/webhooks/telegram', headers=self.headers['acme'], json=callback('/blackout no-such-alert'))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json['status'], 'error')
        self.assertEqual(self.client.get('/blackouts', headers=self.headers['admin']).json['blackouts'], [])
