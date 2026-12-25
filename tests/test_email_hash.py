import re
import unittest
from unittest.mock import patch

from alerta.app import create_app, db, mailer


class EmailHashTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROVIDER': 'basic',
            'EMAIL_VERIFICATION': True,
            'DASHBOARD_URL': 'https://alerta.example.com',
        })
        self.client = self.app.test_client()
        self.addCleanup(db.destroy)

        with patch.object(mailer, 'send_email') as send_email:
            response = self.client.post('/auth/signup', json={'name': 'Ana', 'email': 'ana@partner.example', 'password': 'p4ssw0rd'})
        self.assertEqual(response.status_code, 403, response.data)
        response = self.client.post('/auth/confirm/' + self.link_token(send_email, 'confirm'), json={})
        self.assertEqual(response.status_code, 200, response.data)
        self.headers = {'Authorization': 'Bearer ' + self.login().json['token']}

    @staticmethod
    def link_token(send_email, kind):
        return re.search(rf'/{kind}/([^\s"<]+)', send_email.call_args.kwargs['body']).group(1)

    def login(self):
        return self.client.post('/auth/login', json={'username': 'ana@partner.example', 'password': 'p4ssw0rd'})

    def change_email(self, email):
        response = self.client.put('/user/me', json={'email': email, 'currentPassword': 'p4ssw0rd'}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.data)

    def test_confirmation_link_does_not_confirm_a_later_address(self):
        self.change_email('ana2@partner.example')
        with patch.object(mailer, 'send_email') as send_email:
            response = self.client.post('/auth/login', json={'username': 'ana2@partner.example', 'password': 'p4ssw0rd'})
        self.assertEqual(response.status_code, 403, response.data)
        token = self.link_token(send_email, 'confirm')

        self.change_email('ghost@corp.example')
        response = self.client.post('/auth/confirm/' + token, json={})
        self.assertEqual(response.status_code, 400, response.data)

        response = self.client.post('/auth/login', json={'username': 'ghost@corp.example', 'password': 'p4ssw0rd'})
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(response.json['message'], 'email not verified')

    def test_confirmation_link_for_the_current_address_works(self):
        self.change_email('ana2@partner.example')
        with patch.object(mailer, 'send_email') as send_email:
            self.client.post('/auth/login', json={'username': 'ana2@partner.example', 'password': 'p4ssw0rd'})
        response = self.client.post('/auth/confirm/' + self.link_token(send_email, 'confirm'), json={})
        self.assertEqual(response.status_code, 200, response.data)

    def test_reset_link_dies_when_the_address_changes(self):
        with patch.object(mailer, 'send_email') as send_email:
            response = self.client.post('/auth/forgot', json={'email': 'ana@partner.example'})
        self.assertEqual(response.status_code, 200, response.data)
        token = self.link_token(send_email, 'reset')

        self.change_email('ana2@partner.example')
        response = self.client.post('/auth/reset/' + token, json={'password': 'n3w-p4ssw0rd'})
        self.assertEqual(response.status_code, 400, response.data)
