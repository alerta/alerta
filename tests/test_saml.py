import sys
import types
import unittest
from unittest.mock import MagicMock, patch

import alerta.auth
from alerta.app import create_app, db, plugins
from alerta.auth import auth
from alerta.auth.utils import allowed_origin, url_origin
from alerta.exceptions import ApiError
from alerta.models.user import User


def fake_saml2_modules():
    saml2 = types.ModuleType('saml2')
    saml2.BINDING_HTTP_POST = 'urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST'
    modules = {'saml2': saml2}
    for name in ('client', 'config', 'entity', 'metadata', 'saml'):
        module = types.ModuleType(f'saml2.{name}')
        setattr(saml2, name, module)
        modules[f'saml2.{name}'] = module
    saml2.entity.BINDING_HTTP_POST = saml2.BINDING_HTTP_POST
    return modules


def idp_response(email='alice@example.com'):
    response = MagicMock()
    response.get_identity.return_value = {'givenName': ['Alice'], 'surname': ['Smith'], 'emailAddress': [email]}
    response.get_subject.return_value = MagicMock(text='alice')
    client = MagicMock()
    client.parse_authn_request_response.return_value = response
    return client


class SamlTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # pysaml2 is optional; load the view module without it and without adding routes to the shared blueprint
        with patch.dict(sys.modules, fake_saml2_modules()), patch.object(auth, 'route', lambda *a, **kw: (lambda f: f)):
            from alerta.auth import saml
        cls.saml = saml

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop('alerta.auth.saml', None)
        if hasattr(alerta.auth, 'saml'):
            delattr(alerta.auth, 'saml')

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'BASE_URL': 'https://api.example.com',
            'DASHBOARD_URL': 'https://alerta.example.com/ui/',
            'CORS_ORIGINS': ['https://ops.example.net', r'https?://\w*\.?local\.alerta\.io:?\d*', '*'],
        })

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def acs(self, relay_state=None):
        form = {'SAMLResponse': 'PHNhbWxwOlJlc3BvbnNlLz4='}
        if relay_state is not None:
            form['RelayState'] = relay_state
        with self.app.test_request_context('/auth/saml', method='POST', data=form, base_url='https://api.example.com'):
            self.app.preprocess_request()
            with patch.object(self.saml, 'saml_client', return_value=idp_response()):
                return self.saml.saml_response_from_idp()

    def test_url_origin(self):
        self.assertEqual(url_origin('https://Alerta.Example.com/ui/alerts?x=1'), 'https://alerta.example.com')
        self.assertEqual(url_origin('https://alerta.example.com:443/'), 'https://alerta.example.com')
        self.assertEqual(url_origin('http://localhost:8000/'), 'http://localhost:8000')
        self.assertEqual(url_origin('http://[::1]:8080/'), 'http://[::1]:8080')
        self.assertEqual(url_origin('https://evil.example\\@alerta.example.com/'), 'https://alerta.example.com')
        for url in [None, '', '/ui', 'javascript:alert(1)', 'https://', 'https://host:99999/', "https://a'b/", ['https://a']]:
            self.assertIsNone(url_origin(url), url)

    def test_allowed_origin(self):
        with self.app.test_request_context('/', base_url='https://api.example.com'):
            self.assertEqual(allowed_origin('https://api.example.com/'), 'https://api.example.com')
            self.assertEqual(allowed_origin('https://alerta.example.com/ui/login'), 'https://alerta.example.com')
            self.assertEqual(allowed_origin('https://ops.example.net/'), 'https://ops.example.net')
            self.assertEqual(allowed_origin('http://web.local.alerta.io:8080/'), 'http://web.local.alerta.io:8080')

            self.assertIsNone(allowed_origin('https://evil.example/'))
            self.assertIsNone(allowed_origin('https://local.alerta.io.evil.example/'))
            self.assertIsNone(allowed_origin('https://ops.example.net.evil.example/'))
            self.assertIsNone(allowed_origin('https://alerta.example.com.evil.example/'))
            self.assertIsNone(allowed_origin(None))

    def test_token_not_posted_to_other_origin(self):
        for relay_state in ['https://evil.example/', 'https://local.alerta.io.evil.example/', "x', '*'); alert(1); //", '', None]:
            response = self.acs(relay_state)
            body = response.get_data(as_text=True)
            self.assertEqual(response.status_code, 400, relay_state)
            self.assertNotIn('postMessage', body)
            self.assertNotIn('token', body)
            self.assertIn('not started from an allowed web UI address', body)

    def test_token_posted_to_allowed_origin(self):
        response = self.acs('https://alerta.example.com/ui/login')
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200, body)
        self.assertIn('"token"', body)
        self.assertIn('postMessage(', body)
        self.assertIn(', "https://alerta.example.com");', body)

    def test_token_posted_to_computed_origin_only(self):
        response = self.acs('https://evil.example\\@alerta.example.com/')
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200, body)
        self.assertIn(', "https://alerta.example.com");', body)
        self.assertNotIn('evil', body)

    def test_origin_is_escaped_in_script(self):
        with self.app.test_request_context('/'):
            from flask import render_template
            body = render_template('auth/saml2.html', message={'status': 'ok'}, origin="x'</script><script>alert(1)//")
        self.assertNotIn('</script><script>', body)
        self.assertNotIn("x'", body)

    def test_user_create_failure_is_raised(self):
        with patch.object(User, 'create', side_effect=RuntimeError('duplicate login')):
            with self.assertRaises(ApiError) as cm:
                self.acs('https://alerta.example.com/')
        self.assertEqual(cm.exception.code, 500)
