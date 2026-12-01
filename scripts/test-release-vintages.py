import json
import sqlite3
import subprocess
import unittest


class ReleaseVintagesTest(unittest.TestCase):
    def test_first_release_followed_by_two_revisions_and_a_refresh(self):
        statements = json.loads(subprocess.check_output([
            "node", "-p",
            "JSON.stringify(require('./src/db/release-vintages.ts').releaseVintageStatements)",
        ]))
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE metrics(id TEXT PRIMARY KEY);
            INSERT INTO metrics VALUES ('claims');
            CREATE TABLE metric_period_values (
              metric_id TEXT, reference_period TEXT, first_release_value REAL,
              first_release_at TEXT, revision_1_value REAL, revision_1_at TEXT,
              final_revision_value REAL, revised_released_at TEXT, revised_vintage_date TEXT,
              source_observation_id INTEGER, PRIMARY KEY(metric_id, reference_period)
            );
        """)
        for sql in statements:
            db.execute(sql)
        period = "2025-01-04"
        db.execute("INSERT INTO metric_period_values(metric_id, reference_period, final_revision_value, "
                   "revised_released_at, source_observation_id) VALUES ('claims', ?, 202, '2025-01-09', 1)", (period,))
        db.execute("UPDATE metric_period_values SET first_release_value=202, first_release_at='2025-01-09'")

        def values():
            return db.execute("SELECT first_release_value, revision_1_value, final_revision_value, revision_1_at "
                              "FROM metric_period_values").fetchone()

        self.assertEqual(values(), (202, 202, 202, None))
        for value, date, observation in [(203, "2025-01-16", 2), (202, "2025-01-23", 3), (202, "2025-01-30", 4)]:
            db.execute("UPDATE metric_period_values SET final_revision_value=?, revised_released_at=?, "
                       "source_observation_id=?", (value, date, observation))
            if observation == 2:
                self.assertEqual(values(), (202, 203, 203, "2025-01-16"))
        self.assertEqual(values(), (202, 203, 202, "2025-01-16"))
        self.assertEqual(db.execute("SELECT value FROM metric_release_vintages ORDER BY vintage_at").fetchall(),
                         [(202,), (203,), (202,)])

    def test_fresh_schema_exposes_only_the_final_revision_column(self):
        ddl = subprocess.check_output([
            "node", "-p",
            "require('./src/db/release-vintages.ts').metricPeriodValuesSql",
        ], text=True)
        db = sqlite3.connect(":memory:")
        db.execute(ddl)
        columns = [row[1] for row in db.execute("PRAGMA table_xinfo(metric_period_values)")]
        self.assertNotIn("revised_value", columns)
        self.assertEqual([column for column in columns if column in (
            "first_release_value", "revision_1_value", "final_revision_value",
        )], ["first_release_value", "revision_1_value", "final_revision_value"])


if __name__ == "__main__":
    unittest.main()
