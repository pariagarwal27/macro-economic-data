import importlib.util
from pathlib import Path
import sqlite3
import unittest

spec = importlib.util.spec_from_file_location('oecd_ledger', Path(__file__).with_name('repair-uk-oecd-ledger.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class LedgerRepairTests(unittest.TestCase):
    def test_incompatible_balance_history_is_archived_without_altering_new_index(self):
        db = sqlite3.connect(':memory:')
        db.executescript('''
          CREATE TABLE observations(metric_id TEXT,is_latest INTEGER,value REAL);
          CREATE TABLE releases(metric_id TEXT,value REAL);
          CREATE TABLE source_release_records(metric_id TEXT,value REAL);
          CREATE TABLE metric_release_vintages(metric_id TEXT,value REAL);
          CREATE TABLE metric_period_values(metric_id TEXT,consensus_value REAL,consensus_source TEXT,consensus_captured_at TEXT,
            first_release_value REAL,first_release_at TEXT,revision_1_value REAL,revision_1_at TEXT,final_revision_value REAL);
          INSERT INTO releases VALUES('uk-business-confidence',-8.2);
          INSERT INTO source_release_records VALUES('uk-business-confidence',-8.2);
          INSERT INTO metric_period_values VALUES('uk-business-confidence',-9,'old',NULL,-8.2,'2026-09-17',102.4,'2026-12-10',102.4);
        ''')
        db.executemany('INSERT INTO observations VALUES(?,?,?)', [('uk-business-confidence', 1, 100 + index / 10) for index in range(12)])
        db.commit()
        with db:
            self.assertTrue(module.repair(db))
        self.assertEqual(db.execute('SELECT count(*) FROM observations').fetchone()[0], 12)
        self.assertEqual(tuple(db.execute('SELECT first_release_value,revision_1_value,final_revision_value FROM metric_period_values').fetchone()), (None, None, 102.4))
        self.assertEqual(db.execute('SELECT count(*) FROM releases').fetchone()[0], 0)
        self.assertIn('-8.2', db.execute('SELECT records FROM source_remap_audit').fetchone()[0])
        with db:
            self.assertFalse(module.repair(db))


if __name__ == '__main__':
    unittest.main()
