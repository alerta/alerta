import unittest
from unittest.mock import patch

import psycopg2
import pymongo.errors

from alerta.app import create_app, db, plugins
from alerta.models.enums import Scope
from alerta.models.key import ApiKey


class ErrorDetailTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'CUSTOMER_VIEWS': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'PLUGINS': [],
        })
        self.client = self.app.test_client()
        with self.app.test_request_context('/'):
            self.app.preprocess_request()
            keys = {
                'alice': ApiKey(user='alice@alpha.example', scopes=[Scope.read, Scope.write], text='alice', customer='AlphaCo'),
            }
            self.headers = {name: {'Authorization': f'Key {key.create().key}'} for name, key in keys.items()}

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def test_database_error_text_not_returned(self):
        errors = [
            psycopg2.errors.UniqueViolation('duplicate key value violates unique constraint "alerts_pkey"\nDETAIL:  Key (id)=(bob-alert-id)'),
            pymongo.errors.DuplicateKeyError('E11000 duplicate key error collection: monitoring.alerts index: _id_ dup key: { _id: "bob-alert-id" }'),
        ]
        alert = {'resource': 'web01', 'event': 'node_down', 'environment': 'Production', 'service': ['Web']}
        for error in errors:
            with patch.object(db, 'create_alert', side_effect=error), self.assertLogs(self.app.logger, level='ERROR') as logs:
                response = self.client.post('/alert', headers=self.headers['alice'], json=alert)
            self.assertEqual(response.status_code, 500, response.json)
            self.assertEqual(response.json['message'], 'An internal error has occurred!')
            self.assertFalse(response.json['errors'])
            self.assertNotIn('bob-alert-id', response.get_data(as_text=True))
            self.assertIn('bob-alert-id', '\n'.join(logs.output))

    def test_unhandled_exception_text_not_returned(self):
        @self.app.route('/boom')
        def boom():
            raise RuntimeError('secret internal detail')

        with self.assertLogs(self.app.logger, level='ERROR'):
            response = self.client.get('/boom')
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json['message'], 'An internal error has occurred!')
        self.assertNotIn('secret internal detail', response.get_data(as_text=True))

    def test_api_error_message_kept_when_not_from_database(self):
        response = self.client.post('/alert', headers=self.headers['alice'], json={'resource': 'x'})
        self.assertEqual(response.status_code, 400, response.json)
        self.assertNotEqual(response.json['message'], 'An internal error has occurred!')
