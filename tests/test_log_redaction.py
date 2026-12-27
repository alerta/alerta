import io
import json
import logging
import unittest

from alerta.app import create_app, db, plugins
from alerta.models.enums import Scope
from alerta.models.key import ApiKey
from alerta.utils.audit import AuditTrail

SECRETS = ['Carol-Plaintext-Pw-1', 'Current-Pw-2', 'Client-Chosen-Key-0001', 'Token-Value-3', 'Secret-Value-4',
           'Access-Token-5', 'Nested-Pw-6', 'not-a-real-key-123']


class LogRedactionTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'ADMIN_USERS': ['admin@alerta.io'],
            'LOG_FORMAT': 'json',
            'LOG_LEVEL': 'INFO',
            'AUDIT_TRAIL': ['admin', 'write', 'auth'],
            'AUDIT_LOG': True,
        })
        self.client = self.app.test_client()
        self.stream = io.StringIO()
        self.handler = logging.StreamHandler(self.stream)
        self.handler.setFormatter(logging.root.handlers[0].formatter)
        for f in logging.root.handlers[0].filters:
            self.handler.addFilter(f)
        logging.root.addHandler(self.handler)

    def tearDown(self):
        logging.root.removeHandler(self.handler)
        plugins.plugins.clear()
        db.destroy()

    def test_json_log_redacts_secrets(self):
        self.client.post('/auth/signup', json={'name': 'Carol', 'email': 'carol@example.com', 'password': 'Carol-Plaintext-Pw-1'})
        self.client.post('/auth/login', json={'username': 'carol@example.com', 'password': 'Carol-Plaintext-Pw-1'})
        self.client.put('/user/me', json={'password': 'Carol-Plaintext-Pw-1', 'currentPassword': 'Current-Pw-2'})
        self.client.post('/key', json={'key': 'Client-Chosen-Key-0001', 'token': 'Token-Value-3', 'secret': 'Secret-Value-4',
                                       'access_token': 'Access-Token-5', 'attributes': [{'password': 'Nested-Pw-6'}]})
        self.client.get('/alerts?api-key=not-a-real-key-123&status=open')

        output = self.stream.getvalue()
        records = [json.loads(line) for line in output.splitlines() if line.startswith('{')]
        self.assertTrue(any(r.get('endpoint') == 'auth.signup' for r in records), output)
        for secret in SECRETS:
            self.assertNotIn(secret, output)
        self.assertIn('[REDACTED]', output)
        alerts = [r for r in records if r.get('endpoint') == 'api.search_alerts']
        self.assertTrue(alerts, output)
        self.assertEqual(alerts[0]['url'], 'http://localhost/alerts?status=open')
        self.assertEqual(alerts[0]['reqargs'], {'status': 'open'})

    def test_audit_trail_redacts_secrets(self):
        with self.app.test_request_context('/'):
            admin = ApiKey(user='admin@alerta.io', scopes=[Scope.admin, Scope.read, Scope.write], text='a').create().key
        self.client.post('/key', headers={'Authorization': 'Key ' + admin}, json={'scopes': ['read'], 'key': 'Client-Chosen-Key-0001', 'text': 't'})
        self.client.post(f'/alert?api-key={admin}', json={'resource': 'r', 'event': 'e', 'environment': 'Production', 'service': ['W']})
        self.client.post('/auth/signup', json={'name': 'D', 'email': 'd@example.com', 'password': 'Carol-Plaintext-Pw-1'})

        output = self.stream.getvalue()
        self.assertIn('apikey-created', output)
        self.assertIn('alert-received', output)
        for secret in SECRETS + [admin]:
            self.assertNotIn(secret, output)

    def test_audit_trail_unredacted_when_disabled(self):
        from flask import request
        self.app.config['AUDIT_LOG_REDACT'] = False
        with self.app.test_request_context('/key?api-key=abc', method='POST', json={'key': 'Client-Chosen-Key-0001'}):
            log = json.loads(AuditTrail._fmt(self.app, 'write', 'apikey-created', '', 'u', [], [], 'id', 'key', request=request))
        self.assertIn('api-key=abc', log['request']['url'])
        self.assertIn('Client-Chosen-Key-0001', log['request']['data'])
