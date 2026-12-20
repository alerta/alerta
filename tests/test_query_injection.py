import os
import re
import unittest
from unittest.mock import patch

from alerta.app import create_app, db

LEAK = 'CAST(version() AS int)'
ENVIRONMENT = f"x') OR {LEAK}=1 OR environment IN ('y"
EXPR = '''"$expr": {"$function": {"body": "function(r) { throw new Error('injected') }", "args": ["$resource"], "lang": "js"}}'''


class QueryInjectionTestCase:

    BACKEND = None
    MARKER = None

    def setUp(self):
        test_config = {
            'TESTING': True,
            'AUTH_REQUIRED': False,
        }
        self.app = create_app(test_config)
        if not self.app.config['DATABASE_URL'].startswith(self.BACKEND):
            self.skipTest(f'requires {self.BACKEND}')
        self.client = self.app.test_client()

        for resource in ('net1', 'net2'):
            for severity in ('major', 'critical'):
                response = self.client.post('/alert', json={
                    'resource': resource,
                    'event': 'node_down',
                    'environment': 'Production',
                    'service': ['Network'],
                    'group': 'Network',
                    'severity': severity,
                    'attributes': {'region': 'EMEA'},
                })
                self.assertEqual(response.status_code, 201, response.get_data(as_text=True))

    def tearDown(self):
        db.destroy()

    def get(self, url, **params):
        response = self.client.get(url, query_string=params)
        self.assertNotIn(self.MARKER, response.get_data(as_text=True))
        return response


class PostgresQueryInjectionTestCase(QueryInjectionTestCase, unittest.TestCase):

    BACKEND = 'postgres'
    MARKER = 'PostgreSQL'

    def test_group_by(self):
        for topn in ('count', 'flapping', 'standing'):
            response = self.get(f'/alerts/topn/{topn}', **{'group-by': LEAK})
            self.assertEqual(response.status_code, 400, topn)

            response = self.get(f'/alerts/topn/{topn}', **{'group-by': 'resource'})
            self.assertEqual(response.status_code, 200, topn)
            self.assertEqual(sorted(t['resource'] for t in response.json['top10']), ['net1', 'net2'])

            response = self.get(f'/alerts/topn/{topn}', **{'group-by': 'group'})
            self.assertEqual(response.status_code, 200, topn)
            self.assertEqual([t['group'] for t in response.json['top10']], ['Network'])

    def test_sort_by_attribute(self):
        response = self.get('/alerts', **{'sort-by': f"attributes.k', {LEAK}, attributes->'k"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 2)

        response = self.get('/alerts', **{'sort-by': 'attributes.region'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 2)

    def test_default_field(self):
        response = self.get('/alerts', q='x', **{'q.df': f'''text" ~* 'x' OR {LEAK}=1 OR "text'''})
        self.assertEqual(response.status_code, 400)

        response = self.get('/alerts', q='net1', **{'q.df': 'resource'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 1)

    def test_attribute_filter(self):
        response = self.get('/alerts', **{
            'attributes.x': 'a',
            f'attributes.x)s OR {LEAK}=1 OR attributes @> %(attr_x': 'b',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 0)

        response = self.get('/alerts', **{'attributes.region': 'EMEA'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 2)

    def test_environment_names(self):
        with patch.dict(os.environ, {'ALLOWED_ENVIRONMENTS': f'Production,{re.escape(ENVIRONMENT)}'}):
            response = self.client.post('/alert', json={
                'resource': 'net3',
                'event': 'node_down',
                'environment': ENVIRONMENT,
                'service': ['Network'],
            })
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))

        response = self.get('/environments')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json['environments']), 2)


class MongoQueryInjectionTestCase(QueryInjectionTestCase, unittest.TestCase):

    BACKEND = 'mongodb'
    MARKER = 'injected'

    def test_regex_term(self):
        response = self.get('/alerts', q=f'resource:/", "$options": "i"}}, {EXPR}, "event": {{"$regex": "/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 0)

        response = self.get('/alerts', q='resource:/net[12]/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 2)

    def test_default_field(self):
        response = self.get('/alerts', q='node', **{'q.df': f'resource": {{"$regex": ""}}, {EXPR}, "event'})
        self.assertEqual(response.status_code, 400)

        response = self.get('/alerts', q='net1', **{'q.df': 'resource'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 1)

    def test_default_operator(self):
        response = self.get('/alerts', q='node', **{'q.df': 'resource', 'q.op': f'$regex": ""}}, {EXPR}, "event": {{"$regex'})
        self.assertEqual(response.status_code, 400)

        response = self.get('/alerts', q='net1', **{'q.df': 'resource', 'q.op': '$regex'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 1)
