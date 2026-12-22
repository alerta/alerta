import json
import unittest
from urllib.parse import urlencode

from alerta.app import create_app, db


class HistoryApiTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'HISTORY_ON_VALUE_CHANGE': True})
        self.client = self.app.test_client()

        # one 'new' entry, then one value-change entry per duplicate: 7 entries at 00:00 .. 00:06
        for minute in range(7):
            response = self.client.post('/alert', json={
                'resource': 'web01',
                'event': 'HighLoad',
                'environment': 'Production',
                'service': ['Web'],
                'severity': 'major',
                'value': str(minute),
                'createTime': f'2026-01-01T00:0{minute}:00.000Z'
            })
            self.assertEqual(response.status_code, 201, response.data)

    def tearDown(self):
        db.destroy()

    def history(self, status_code=200, **params):
        response = self.client.get('/alerts/history?' + urlencode(params))
        self.assertEqual(response.status_code, status_code, response.data)
        return json.loads(response.data.decode('utf-8'))

    def test_paging(self):
        data = self.history(**{'page-size': 3})
        self.assertEqual(data['total'], 7)
        self.assertEqual((data['page'], data['pageSize'], data['pages'], data['more']), (1, 3, 3, True))
        self.assertEqual([h['value'] for h in data['history']], ['6', '5', '4'])

        data = self.history(**{'page-size': 3, 'page': 3})
        self.assertEqual((data['page'], data['pages'], data['more']), (3, 3, False))
        self.assertEqual([h['value'] for h in data['history']], ['0'])
        self.assertEqual(data['total'], 7)

        self.history(status_code=416, **{'page-size': 3, 'page': 4})

    def test_date_range_selects_history_entries(self):
        data = self.history(**{'from-date': '2026-01-01T00:02:00.000Z', 'to-date': '2026-01-01T00:04:00.000Z'})
        self.assertEqual(data['total'], 2)
        self.assertEqual([h['value'] for h in data['history']], ['4', '3'])

        data = self.history(**{'from-date': '2026-01-01T00:05:00.000Z', 'page-size': 1})
        self.assertEqual((data['total'], data['pages']), (1, 1))
        self.assertEqual([h['value'] for h in data['history']], ['6'])

    def test_date_range_combines_with_filters(self):
        data = self.history(**{'to-date': '2026-01-01T00:01:00.000Z', 'environment': 'Production'})
        self.assertEqual(data['total'], 2)

        data = self.history(**{'to-date': '2026-01-01T00:01:00.000Z', 'environment': 'Development'})
        self.assertEqual((data['total'], data['pages'], data['more'], data['history']), (0, 0, False, []))

    def test_invalid_date(self):
        data = self.history(status_code=400, **{'from-date': 'yesterday'})
        self.assertIn('ISO 8601', data['message'])
