import unittest
from unittest.mock import patch

from alerta.app import create_app, db, mailer

ATTACKER = 'https://attacker.example/'


class EmailLinksTestCase(unittest.TestCase):

    def create_app(self, **config):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROVIDER': 'basic',
            **config,
        })
        self.client = self.app.test_client()

    def tearDown(self):
        db.destroy()

    def signup(self):
        return self.client.post('/auth/signup', json={
            'name': 'Foo User',
            'email': 'user@foo.com',
            'password': 'f00f00f00',
        }, headers={'Referer': ATTACKER})

    def test_password_reset_link_uses_dashboard_url(self):
        self.create_app(DASHBOARD_URL='https://alerta.example.com/')
        self.assertEqual(self.signup().status_code, 200)

        with patch.object(mailer, 'send_email') as send_email:
            response = self.client.post('/auth/forgot', json={'email': 'user@foo.com'}, headers={'Referer': ATTACKER})
        self.assertEqual(response.status_code, 200)
        body = send_email.call_args.kwargs['body']
        self.assertIn('https://alerta.example.com/reset/', body)
        self.assertNotIn('attacker', body)

    def test_confirmation_link_uses_dashboard_url(self):
        self.create_app(DASHBOARD_URL='https://alerta.example.com', EMAIL_VERIFICATION=True)

        with patch.object(mailer, 'send_email') as send_email:
            response = self.signup()
        self.assertEqual(response.status_code, 403)
        body = send_email.call_args.kwargs['body']
        self.assertIn('https://alerta.example.com/confirm/', body)
        self.assertNotIn('attacker', body)

    def test_no_link_without_dashboard_url(self):
        self.create_app()
        self.assertEqual(self.signup().status_code, 200)

        with patch.object(mailer, 'send_email') as send_email:
            response = self.client.post('/auth/forgot', json={'email': 'user@foo.com'}, headers={'Referer': ATTACKER})
        self.assertEqual(response.status_code, 500)
        send_email.assert_not_called()

        response = self.client.post('/auth/forgot', json={'email': 'nobody@foo.com'})
        self.assertEqual(response.status_code, 500)

    def test_forgot_does_not_reveal_accounts(self):
        self.create_app(DASHBOARD_URL='https://alerta.example.com/')
        self.assertEqual(self.signup().status_code, 200)
        self.assertEqual(self.client.post('/auth/signup', json={
            'name': 'Bar User', 'email': 'inactive@foo.com', 'password': 'b4rb4rb4r'}).status_code, 200)
        from alerta.models.user import User
        with self.app.app_context():
            User.find_by_email('inactive@foo.com').update(status='inactive')

        responses = {}
        with patch.object(mailer, 'send_email') as send_email:
            for email in ('user@foo.com', 'inactive@foo.com', 'nobody@foo.com'):
                r = self.client.post('/auth/forgot', json={'email': email})
                responses[email] = (r.status_code, r.get_json())
        self.assertEqual(send_email.call_count, 1)
        self.assertEqual(send_email.call_args.args[0], 'user@foo.com')
        self.assertEqual(responses['user@foo.com'][0], 200)
        self.assertEqual(responses['user@foo.com'], responses['inactive@foo.com'])
        self.assertEqual(responses['user@foo.com'], responses['nobody@foo.com'])
