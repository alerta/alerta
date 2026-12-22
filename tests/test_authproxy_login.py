import json
import unittest

from alerta.app import create_app, db, plugins


class AuthProxyLoginTestCase(unittest.TestCase):

    def app(self, **config):
        app = create_app({
            'TESTING': True,
            'AUTH_REQUIRED': True,
            'AUTH_PROXY': True,
            'AUTH_PROXY_ROLES_SEPARATOR': ';',
            'ADMIN_USERS': ['admin@alerta.io'],
            **config
        })
        return app.test_client()

    def tearDown(self):
        plugins.plugins.clear()
        db.destroy()

    def login(self, client, user, roles='user', status_code=200):
        response = client.get('/auth/proxy', headers={'X-Proxy-User': user, 'X-Proxy-Roles': roles})
        self.assertEqual(response.status_code, status_code, response.data)
        return {'Authorization': 'Bearer ' + json.loads(response.data.decode('utf-8'))['token']} if status_code == 200 else None

    def find_user(self, client, admin, login):
        users = json.loads(client.get('/users', headers=admin).data.decode('utf-8'))['users']
        return next(u for u in users if u['login'] == login)

    def test_config_says_proxy_auth_is_on(self):
        self.assertTrue(json.loads(self.app().get('/config').data)['auth_proxy'])
        self.assertFalse(json.loads(self.app(AUTH_PROXY=False).get('/config').data)['auth_proxy'])

    def test_login_returns_a_token_for_the_proxy_user(self):
        client = self.app()
        bearer = self.login(client, 'jane@example.com', roles='ops;admin')

        userinfo = json.loads(client.get('/userinfo', headers=bearer).data)
        self.assertEqual(userinfo['preferred_username'], 'jane@example.com')
        self.assertEqual(userinfo['provider'], 'proxy')
        self.assertIn('admin', userinfo['scope'].split())
        self.assertEqual(client.get('/users', headers=bearer).status_code, 200)

    def test_several_users_can_sign_up(self):
        client = self.app()
        for user in ('a@example.com', 'b@example.com', 'c@example.com'):
            self.login(client, user)

    def test_login_needs_proxy_auth(self):
        response = self.app().get('/auth/proxy')
        self.assertEqual(response.status_code, 401)
        self.login(self.app(AUTH_PROXY=False), 'jane@example.com', status_code=401)

    def test_unknown_user_without_auto_signup(self):
        self.login(self.app(AUTH_PROXY_AUTO_SIGNUP=False), 'new@example.com', status_code=403)

    def test_inactive_user_cannot_log_in(self):
        client = self.app()
        admin = self.login(client, 'admin@alerta.io', roles='admin')
        self.login(client, 'jane@example.com')
        jane = self.find_user(client, admin, 'jane@example.com')
        response = client.put(f"/user/{jane['id']}", json={'status': 'inactive'}, headers=admin)
        self.assertEqual(response.status_code, 200, response.data)

        self.login(client, 'jane@example.com', status_code=403)

    def test_customers_come_from_group_names(self):
        client = self.app(CUSTOMER_VIEWS=True)
        admin = self.login(client, 'admin@alerta.io', roles='admin')
        self.login(client, 'jane@example.com', status_code=403)  # no customer yet, but the user is created

        response = client.post('/group', json={'name': 'acme-ops', 'text': 'ACME operators'}, headers=admin)
        self.assertEqual(response.status_code, 201, response.data)
        group_id = json.loads(response.data)['id']
        jane = self.find_user(client, admin, 'jane@example.com')
        self.assertEqual(client.put(f"/group/{group_id}/user/{jane['id']}", json={}, headers=admin).status_code, 200)
        response = client.post('/customer', json={'customer': 'ACME', 'match': 'acme-ops'}, headers=admin)
        self.assertEqual(response.status_code, 201, response.data)

        bearer = self.login(client, 'jane@example.com')
        self.assertEqual(json.loads(client.get('/userinfo', headers=bearer).data)['customers'], ['ACME'])

        response = client.get('/alerts', headers={'X-Proxy-User': 'jane@example.com', 'X-Proxy-Roles': 'user'})
        self.assertEqual(response.status_code, 200, response.data)
