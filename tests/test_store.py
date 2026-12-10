import sqlite3
import unittest
from v4invest.store import initialize, save_snapshot

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize(self.db)

    def tearDown(self):
        self.db.close()

    def test_duplicate_payload_does_not_duplicate_snapshot(self):
        a = save_snapshot(self.db, 'tsetmc', 'https://cdn.tsetmc.com/api/example', {'price': 100}, '2026-11-24T12:00:00+00:00')
        b = save_snapshot(self.db, 'tsetmc', 'https://cdn.tsetmc.com/api/example', {'price': 100}, '2026-11-24T12:00:01+00:00')
        self.assertEqual(a, b)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0], 2)

    def test_changed_payload_preserves_history(self):
        for value in (100, 101):
            save_snapshot(self.db, 'codal', 'https://search.codal.ir/example', {'value': value}, '2026-11-24T12:00:00+00:00')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0], 2)

    def test_non_json_number_rejected(self):
        with self.assertRaises(ValueError):
            save_snapshot(self.db, 'codal', 'https://search.codal.ir/example', {'x': float('nan')}, '2026-11-24T12:00:00+00:00')

    def test_missing_timezone_rejected(self):
        with self.assertRaises(ValueError):
            save_snapshot(self.db, 'codal', 'https://search.codal.ir/example', {}, '2026-11-24T12:00:00')


class MigrationTests(unittest.TestCase):
    def test_versions_recorded_and_idempotent(self):
        from v4invest.prices import initialize_prices
        db = sqlite3.connect(':memory:')
        initialize_prices(db); initialize_prices(db)
        versions = dict(db.execute('SELECT component, version FROM schema_versions'))
        self.assertEqual(versions, {'store': 1, 'prices': 1})

    def test_existing_unversioned_database_is_adopted(self):
        from v4invest.store import SCHEMA
        db = sqlite3.connect(':memory:')
        db.executescript(SCHEMA)
        db.execute("INSERT INTO snapshots(source_id,source_url,content_sha256,payload_json) VALUES('s','https://x','h','{}')")
        initialize(db)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0], 1)

    def test_newer_database_is_refused(self):
        from v4invest.store import migrate
        db = sqlite3.connect(':memory:')
        migrate(db, 'x', ['CREATE TABLE a(i)', 'CREATE TABLE b(i)'])
        with self.assertRaises(ValueError):
            migrate(db, 'x', ['CREATE TABLE a(i)'])
        self.assertEqual(migrate(db, 'x', ['CREATE TABLE a(i)', 'CREATE TABLE b(i)', 'ALTER TABLE a ADD COLUMN j']), 3)
        self.assertIn('j', [c[1] for c in db.execute('PRAGMA table_info(a)')])
