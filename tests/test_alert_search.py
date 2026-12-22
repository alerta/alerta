import json
import unittest
from urllib.parse import urlencode

from alerta.app import create_app, db


class AlertSearchTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()

        alerts = [
            {'resource': 'web01', 'event': 'NodeDown', 'environment': 'Production', 'service': ['Web'],
             'severity': 'critical', 'text': 'Node is not responding', 'tags': ['dc1'], 'attributes': {'site': 'Oslo'}},
            {'resource': 'db01', 'event': 'HighCPU', 'environment': 'Production', 'service': ['Database'],
             'severity': 'major', 'value': '95%', 'text': 'CPU usage above threshold', 'tags': ['dc2_east']},
            {'resource': 'app01', 'event': 'DiskFull', 'environment': 'Development', 'service': ['Storage'],
             'severity': 'minor', 'group': 'Capacity', 'text': 'Disk usage critical', 'attributes': {'ticket': 4711}},
        ]
        self.ids = {}
        for alert in alerts:
            response = self.client.post('/alert', json=alert)
            self.assertEqual(response.status_code, 201, response.data)
            self.ids[alert['event']] = json.loads(response.data.decode('utf-8'))['id']

    def tearDown(self):
        db.destroy()

    def search(self, text, path='/alerts', **params):
        response = self.client.get(path + '?' + urlencode(dict(params, search=text)))
        self.assertEqual(response.status_code, 200, response.data)
        return json.loads(response.data.decode('utf-8'))

    def events(self, text, **params):
        return sorted(a['event'] for a in self.search(text, **params)['alerts'])

    def test_search_matches_any_field_case_insensitively(self):
        self.assertEqual(self.events('WEB01'), ['NodeDown'])          # resource
        self.assertEqual(self.events('highcpu'), ['HighCPU'])         # event
        self.assertEqual(self.events('develop'), ['DiskFull'])        # environment
        self.assertEqual(self.events('databa'), ['HighCPU'])          # service
        self.assertEqual(self.events('capacity'), ['DiskFull'])       # group
        self.assertEqual(self.events('95'), ['HighCPU'])              # value
        self.assertEqual(self.events('responding'), ['NodeDown'])     # text
        self.assertEqual(self.events('DC1'), ['NodeDown'])            # tags
        self.assertEqual(self.events('oslo'), ['NodeDown'])           # attribute value
        self.assertEqual(self.events('4711'), ['DiskFull'])           # non-string attribute value
        self.assertEqual(self.events('usage'), ['DiskFull', 'HighCPU'])
        self.assertEqual(self.events('nothing-matches-this'), [])

    def test_search_is_literal(self):
        self.assertEqual(self.events('%'), ['HighCPU'])
        self.assertEqual(self.events('2_e'), ['HighCPU'])
        self.assertEqual(self.events('c_1'), [])
        self.assertEqual(self.events('.*'), [])
        self.assertEqual(self.events('site'), [])  # attribute keys are not searched

    def test_search_combines_with_filters_and_paging(self):
        self.assertEqual(self.events('usage', environment='Production'), ['HighCPU'])

        data = self.search('usage', **{'page-size': 1})
        self.assertEqual(len(data['alerts']), 1)
        self.assertEqual(data['total'], 2)

    def test_search_applies_to_counts_and_environments(self):
        data = self.search('usage', path='/alerts/count')
        self.assertEqual(data['total'], 2)

        data = self.search('usage', path='/environments')
        self.assertEqual(
            sorted((e['environment'], e['count']) for e in data['environments']),
            [('Development', 1), ('Production', 1)]
        )

    def test_search_on_history(self):
        data = self.search('responding', path='/alerts/history')
        self.assertTrue(data['history'])
        self.assertEqual({h['event'] for h in data['history']}, {'NodeDown'})
