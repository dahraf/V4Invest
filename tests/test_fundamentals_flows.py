import sqlite3
import unittest
from v4invest.flows import flow_history, flow_summary, import_flows, initialize_flows
from v4invest.fundamentals import facts, import_facts, initialize_fundamentals, trailing_twelve_months

URL = 'https://example.org/synthetic-facts'
OBS = '2026-06-01T12:00:00+03:30'


def fact(metric, value, end, months, published, **kw):
    row = {'instrument_id': '1', 'metric': metric, 'period_end': end, 'period_months': months,
           'scope': 'consolidated', 'audited': False, 'published_at': published, 'value': value,
           'unit': 'IRR_million', 'currency': 'IRR'}
    row.update(kw)
    return row


class FundamentalTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_fundamentals(self.db)

    def tearDown(self):
        self.db.close()

    def add(self, rows, source='codal-synthetic'):
        return import_facts(self.db, source, URL, OBS, rows)

    def test_units_negative_values_and_ttm(self):
        self.add([fact('net_income', '1200', '2025-03-20', 12, '2025-05-01T10:00:00+03:30'),
                  fact('net_income', '-50', '2025-06-21', 3, '2025-07-20T10:00:00+03:30'),
                  fact('net_income', '300', '2024-06-20', 3, '2024-07-20T10:00:00+03:30')])
        ttm = trailing_twelve_months(self.db, '1', 'net_income')
        self.assertEqual(ttm['value'], str((1200 - 50 - 300) * 1_000_000))
        self.assertEqual(len(ttm['basis']), 3)

    def test_point_in_time_uses_publication_not_period_end(self):
        self.add([fact('net_income', '1200', '2025-03-20', 12, '2025-05-01T10:00:00+03:30')])
        self.assertEqual(facts(self.db, '1', 'net_income', as_of='2025-04-30T10:00:00+03:30'), [])
        self.assertEqual(len(facts(self.db, '1', 'net_income', as_of='2025-05-02T10:00:00+03:30')), 1)

    def test_preference_and_conflict(self):
        self.add([fact('revenue', '100', '2025-03-20', 12, '2025-05-01T10:00:00+03:30', scope='standalone'),
                  fact('revenue', '110', '2025-03-20', 12, '2025-05-01T10:00:00+03:30'),
                  fact('revenue', '115', '2025-03-20', 12, '2025-06-01T10:00:00+03:30', audited=True)])
        best = facts(self.db, '1', 'revenue')[0]
        self.assertEqual((best['value'], best['audited'], best['scope']), ('115000000', True, 'consolidated'))
        self.add([fact('revenue', '999', '2025-03-20', 12, '2025-06-01T10:00:00+03:30', audited=True)], source='other')
        self.assertTrue(facts(self.db, '1', 'revenue')[0]['conflict'])

    def test_validation(self):
        bad = [{'metric': 'ebitda'}, {'period_months': 4}, {'scope': 'group'}, {'audited': 'yes'},
               {'unit': 'toman'}, {'currency': None}, {'value': 1.5}, {'value': None},
               {'published_at': '2025-03-01T10:00:00+03:30'}, {'published_at': '2026-07-01T10:00:00+03:30'},
               {'metric': 'shares_outstanding', 'unit': 'IRR'}, {'document_url': 'http://x'}, {'extra': 1}]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValueError):
                row = fact('revenue', '1', '2025-03-20', 12, '2025-05-01T10:00:00+03:30')
                row.update(change)
                self.add([row])
        self.add([fact('shares_outstanding', '1000', '2025-03-20', 12, '2025-05-01T10:00:00+03:30',
                       unit='shares', currency=None)])


def flow(day, ib, isv, ibc, isc, vol='100'):
    return {'instrument_id': '1', 'trade_date': day, 'currency': 'IRR',
            'individual_buy_value': ib, 'individual_sell_value': isv,
            'individual_buy_count': ibc, 'individual_sell_count': isc,
            'individual_buy_volume': vol, 'individual_sell_volume': vol,
            'institutional_buy_volume': '0', 'institutional_sell_volume': '0'}


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_flows(self.db)

    def test_buyer_power_and_net_inflow(self):
        import_flows(self.db, 'synthetic', URL, OBS, [flow('2026-05-30', '2000', '1000', 10, 20),
                                                      flow('2026-05-31', '1000', '1000', 10, 10)])
        summary = flow_summary(flow_history(self.db, '1'))
        # avg buy ticket 3000/20=150, avg sell 2000/30≈66.67 → 2.25
        self.assertEqual((summary['individual_net_inflow'], summary['buyer_power'], summary['days']), ('1000', '2.25', 2))

    def test_volume_balance_checked(self):
        row = flow('2026-05-30', '1', '1', 1, 1)
        row['institutional_buy_volume'] = '5'
        with self.assertRaises(ValueError):
            import_flows(self.db, 'synthetic', URL, OBS, [row])


if __name__ == '__main__':
    unittest.main()
