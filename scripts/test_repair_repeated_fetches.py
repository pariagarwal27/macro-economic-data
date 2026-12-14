import importlib.util
import sqlite3
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('repair_repeated_fetches', Path(__file__).with_name('repair-repeated-fetches.py'))
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


class RepairTests(unittest.TestCase):
    def test_fake_first_revision_is_replaced_by_first_retained_genuine_revision(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.executescript('''
          CREATE TABLE metrics(id TEXT,frequency TEXT);
          INSERT INTO metrics VALUES ('cpi','monthly');
          CREATE TABLE releases(id INTEGER PRIMARY KEY,metric_id TEXT,period_date TEXT,released_at TEXT,value REAL,notes TEXT);
          INSERT INTO releases VALUES (1,'cpi','2026-10-01','2026-11-10',3.1,'Official'),
            (2,'cpi','2026-10-01','2026-11-11',3.1,'Live official'),
            (3,'cpi','2026-10-01','2026-11-12',3.2,'Live official');
          CREATE TABLE metric_period_values(metric_id TEXT,reference_period TEXT,revision_1_value REAL,revision_1_at TEXT,
            final_revision_value REAL,revised_released_at TEXT,revised_vintage_date TEXT);
          INSERT INTO metric_period_values VALUES ('cpi','2026-10-01',3.1,'2026-11-11',3.2,'2026-11-12','2026-11-12');
        ''')
        repair.repair(db, repair.find_repeated_fetches(db))
        self.assertEqual(tuple(db.execute('SELECT revision_1_value,revision_1_at,final_revision_value FROM metric_period_values').fetchone()),
                         (3.2, '2026-11-12', 3.2))

    def test_repair_preserves_genuine_observation_only_revisions(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.executescript('''
          CREATE TABLE metrics(id TEXT,frequency TEXT);
          INSERT INTO metrics VALUES ('ppi','monthly');
          CREATE TABLE releases(id INTEGER PRIMARY KEY,metric_id TEXT,period_date TEXT,released_at TEXT,value REAL,notes TEXT);
          INSERT INTO releases VALUES (1,'ppi','2026-08-01','2026-09-16',6.1,'Official'),
            (2,'ppi','2026-08-01','2026-10-21T06:00:15Z',6.1,'Live official');
          CREATE TABLE metric_period_values(metric_id TEXT,reference_period TEXT,revision_1_value REAL,revision_1_at TEXT,
            final_revision_value REAL,revised_released_at TEXT,revised_vintage_date TEXT);
          INSERT INTO metric_period_values VALUES ('ppi','2026-08-01',6.6,'2026-10-21',6.7,'2026-12-09','revision-2026-12-09');
        ''')
        before = dict(db.execute('SELECT * FROM metric_period_values').fetchone())
        repair.repair(db, repair.find_repeated_fetches(db))
        self.assertEqual(dict(db.execute('SELECT * FROM metric_period_values').fetchone()), before)

    def test_repeated_downloads_removed_but_revisions_new_periods_and_stages_survive(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.executescript('''
          CREATE TABLE metrics(id TEXT,frequency TEXT);
          INSERT INTO metrics VALUES ('monthly','monthly'),('gdp','quarterly');
          CREATE TABLE releases(id INTEGER PRIMARY KEY,metric_id TEXT,period_date TEXT,
            released_at TEXT,value REAL,notes TEXT);
          INSERT INTO releases VALUES
            (1,'monthly','2026-10-01','2026-11-10',3.1,'Live official'),
            (2,'monthly','2026-10-01','2026-12-09',3.1,'Live official'),
            (3,'monthly','2026-10-01','2026-12-10',3.2,'Live official'),
            (4,'monthly','2026-11-01','2026-12-10',3.2,'Live official'),
            (5,'monthly','2026-11-01','2026-12-11',3.2,'[release-stage:final] Live official'),
            (6,'gdp','2026-07-01','2026-10-30',0.2,'Live official'),
            (7,'gdp','2026-07-01','2026-11-13',0.2,'Live official');
        ''')
        candidates = repair.find_repeated_fetches(db)
        self.assertEqual([r['id'] for r in candidates], [2])
        self.assertEqual(repair.repair(db, candidates), 1)
        self.assertEqual([r[0] for r in db.execute('SELECT id FROM releases ORDER BY id')], [1, 3, 4, 5, 6, 7])
        self.assertEqual(db.execute('SELECT count(*) FROM repeat_fetch_repair_audit').fetchone()[0], 1)
        self.assertEqual(repair.find_repeated_fetches(db), [])


if __name__ == '__main__':
    unittest.main()
