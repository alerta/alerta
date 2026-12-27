import unittest
from unittest.mock import MagicMock, patch

import jwt

from alerta.app import create_app, db, plugins
from alerta.auth import oidc
from alerta.exceptions import ApiError
from alerta.models.user import User

VICTIM_ID = 'victim-account-id'


class OidcLinkingTestCase(unittest.TestCase):

    def setUp(self):
        self.config = {
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROVIDER': 'basic',
            'OAUTH2_CLIENT_ID': 'alerta-ui',
            'ADMIN_USERS': ['admin@alerta.io'],
        }

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def login(self, userinfo, **config):
        app = create_app({**self.config, **config})
        with app.test_request_context('/'):
            app.preprocess_request()
            if not User.find_by_id(VICTIM_ID):
                User(id=VICTIM_ID, name='Victim', login='victim@corp.example', password='', email='victim@corp.example',
                     roles=['admin'], text='', email_verified=True).create()
            with patch.object(oidc.requests, 'get', return_value=MagicMock(json=MagicMock(return_value=userinfo))):
                response = oidc.complete_login('https://idp.example/userinfo', 'Bearer', 'access-token', id_token={})
            claims = jwt.decode(response.json['token'], options={'verify_signature': False})
            return claims, User.count()

    def userinfo(self, sub='attacker-subject', **claims):
        return {'sub': sub, 'name': 'Someone', 'preferred_username': 'someone', 'email': 'victim@corp.example', **claims}

    def test_no_link_without_email_verified_claim(self):
        with self.assertRaises(ApiError) as cm:
            self.login(self.userinfo())
        self.assertEqual(cm.exception.code, 403)
        self.assertIn('did not verify the e-mail address', cm.exception.message)

    def test_no_link_when_email_not_verified(self):
        for value in [False, 'false', 'False', 0, None, '']:
            with self.assertRaises(ApiError, msg=repr(value)):
                self.login(self.userinfo(email_verified=value))

    def test_link_when_email_verified(self):
        for value in [True, 'true']:
            claims, users = self.login(self.userinfo(email_verified=value))
            self.assertEqual(claims['oid'], VICTIM_ID)
            self.assertEqual(claims['sub'], 'attacker-subject')
            self.assertIs(claims['email_verified'], True)
            self.assertEqual(users, 1)

    def test_link_when_unverified_email_is_trusted(self):
        claims, _ = self.login(self.userinfo(), OIDC_ASSUME_EMAIL_VERIFIED=True)
        self.assertEqual(claims['oid'], VICTIM_ID)

        with self.assertRaises(ApiError):
            self.login(self.userinfo(email_verified=False), OIDC_ASSUME_EMAIL_VERIFIED=True)

    def test_no_link_when_disabled(self):
        claims, users = self.login(self.userinfo(email='other@corp.example', email_verified=True), OIDC_LINK_USER_EMAIL=False)
        self.assertNotIn('oid', claims)
        self.assertEqual(users, 2)

    def test_idp_without_email_verified_keeps_subject_account(self):
        userinfo = {'sub': 'entra-subject', 'name': 'Alice', 'preferred_username': 'alice@corp.example', 'email': 'alice@corp.example'}

        claims, users = self.login(userinfo)
        self.assertEqual(claims['sub'], 'entra-subject')
        self.assertNotIn('oid', claims)
        self.assertIs(claims['email_verified'], False)
        self.assertEqual(users, 2)

        claims, users = self.login(userinfo)
        self.assertEqual(claims['sub'], 'entra-subject')
        self.assertNotIn('oid', claims)
        self.assertEqual(users, 2)

    def test_subject_account_found_before_email(self):
        userinfo = self.userinfo(sub='alice-subject', email='alice@corp.example', email_verified=True)
        self.login(userinfo)
        claims, users = self.login({**userinfo, 'email': 'alice.new@corp.example'})
        self.assertEqual(claims['sub'], 'alice-subject')
        self.assertNotIn('oid', claims)
        self.assertEqual(claims['email'], 'alice.new@corp.example')
        self.assertEqual(users, 2)

    def test_unverified_email_login_is_not_an_admin_user(self):
        userinfo = {'sub': 'new-subject', 'name': 'Mallory', 'email': 'admin@alerta.io'}
        claims, _ = self.login({**userinfo, 'email_verified': False})
        self.assertNotIn('admin', claims['scope'].split())
        claims, _ = self.login({**userinfo, 'email_verified': True})
        self.assertIn('admin', claims['scope'].split())

    def test_unverified_email_domain_is_not_allowed(self):
        userinfo = {'sub': 'new-subject', 'name': 'Mallory', 'preferred_username': 'mallory', 'email': 'mallory@corp.example'}
        with self.assertRaises(ApiError) as cm:
            self.login({**userinfo, 'email_verified': False}, ALLOWED_EMAIL_DOMAINS=['corp.example'])
        self.assertEqual(cm.exception.code, 403)
        claims, _ = self.login({**userinfo, 'email_verified': True}, ALLOWED_EMAIL_DOMAINS=['corp.example'])
        self.assertEqual(claims['preferred_username'], 'mallory')

    def test_unverified_email_domain_selects_no_customer(self):
        from alerta.models.customer import Customer
        app = create_app({**self.config, 'CUSTOMER_VIEWS': True})
        with app.test_request_context('/'):
            app.preprocess_request()
            Customer(match='corp.example', customer='Corp').create()
        userinfo = {'sub': 'new-subject', 'name': 'Mallory', 'preferred_username': 'mallory', 'email': 'mallory@corp.example'}
        with self.assertRaises(ApiError) as cm:
            self.login({**userinfo, 'email_verified': False}, CUSTOMER_VIEWS=True)
        self.assertEqual(cm.exception.code, 403)
        claims, _ = self.login({**userinfo, 'email_verified': True}, CUSTOMER_VIEWS=True)
        self.assertEqual(claims['customers'], ['Corp'])
