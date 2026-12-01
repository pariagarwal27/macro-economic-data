"""Consolidate the integrated release-history table into one final value column."""

import argparse
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data/macro-with-release-history.db"

SINGLE_REVISIONS = """
    SELECT v.metric_id,v.reference_period,min(v.vintage_at) AS vintage_at,min(v.value) AS value
    FROM metric_release_vintages v
    JOIN metric_period_values p USING(metric_id,reference_period)
    WHERE v.is_first_release=0 AND date(v.vintage_at)>date(p.first_release_at)
    GROUP BY v.metric_id,v.reference_period
    HAVING count(DISTINCT date(v.vintage_at))=1 AND count(DISTINCT v.value)=1
"""


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


def consolidate(db, ddl):
    columns = db.execute("PRAGMA table_xinfo(metric_period_values)").fetchall()
    by_name = {row[1]: row for row in columns}
    if "revised_value" not in by_name and by_name["final_revision_value"][6] == 0:
        return 0, 0
    if "revised_value" not in by_name or (
        "final_revision_value" in by_name and by_name["final_revision_value"][6] == 0
    ):
        raise RuntimeError("Unexpected final revision schema")

    # Reinstall the affected triggers in their original order, including the
    # precision and cutoff triggers that run alongside the observation mirror.
    triggers = db.execute("""
        SELECT name,sql FROM sqlite_schema WHERE type='trigger' AND tbl_name IN (
            SELECT tbl_name FROM sqlite_schema WHERE type='trigger' AND sql LIKE '%metric_period_values%'
        ) ORDER BY rowid
    """).fetchall()
    views = db.execute("""
        SELECT name,sql FROM sqlite_schema WHERE type='view' AND sql LIKE '%metric_period_values%'
        ORDER BY rowid
    """).fetchall()
    indexes = db.execute("""
        SELECT name,sql FROM sqlite_schema
        WHERE type='index' AND tbl_name='metric_period_values' AND sql IS NOT NULL
    """).fetchall()

    db.execute(ddl.replace("IF NOT EXISTS metric_period_values", "metric_period_values_next", 1))
    names = [r[1] for r in db.execute("PRAGMA table_info(metric_period_values_next)")]
    old_fields = {
        "final_revision_value": "revised_value",
        "revision_1_value": "revision_1_value" if "revision_1_value" in by_name else "first_release_value",
        "revision_1_at": "revision_1_at" if "revision_1_at" in by_name else None,
    }
    source = ",".join(identifier(old_fields.get(name, name)) if old_fields.get(name, name)
                      else "NULL" for name in names)
    target = ",".join(map(identifier, names))
    db.execute(f"INSERT INTO metric_period_values_next(rowid,{target}) "
               f"SELECT rowid,{source} FROM metric_period_values")
    if db.execute(f"SELECT rowid,{source} FROM metric_period_values EXCEPT "
                  f"SELECT rowid,{target} FROM metric_period_values_next LIMIT 1").fetchone():
        raise RuntimeError("Release history changed during the table migration")
    for name, _ in triggers:
        db.execute(f"DROP TRIGGER {identifier(name)}")
    for name, _ in reversed(views):
        db.execute(f"DROP VIEW {identifier(name)}")
    db.execute("DROP TABLE metric_period_values")
    db.execute("ALTER TABLE metric_period_values_next RENAME TO metric_period_values")
    for _, sql in indexes + views + triggers:
        db.execute(re.sub(r"\brevised_value\b", "final_revision_value", sql))

    # A newer, different value can already be backed by a saved observation
    # even if it had never been copied into the dated revision ledger.
    snapshots = db.execute(f"""
        WITH single AS ({SINGLE_REVISIONS})
        INSERT INTO metric_release_vintages(
          metric_id,reference_period,vintage_at,source,value,original_value)
        SELECT p.metric_id,p.reference_period,o.released_at,'existing-final-snapshot',
               p.final_revision_value,coalesce(i.original_value,cast(o.value AS TEXT))
        FROM metric_period_values p
        JOIN single s USING(metric_id,reference_period)
        JOIN observations o ON o.id=p.source_observation_id AND o.metric_id=p.metric_id
          AND o.date=p.reference_period AND o.value=p.final_revision_value AND o.is_latest=1
          AND o.released_at=p.revised_released_at
        LEFT JOIN incoming_observation_precision i ON i.observation_id=o.id AND i.released_at=o.released_at
        WHERE p.final_revision_value<>s.value AND date(o.released_at)>date(s.vintage_at)
        ON CONFLICT DO NOTHING
        RETURNING metric_id
    """).fetchall()
    aligned = db.execute(f"""
        WITH single AS ({SINGLE_REVISIONS})
        UPDATE metric_period_values AS p SET revision_1_value=s.value,final_revision_value=s.value,
            revision_1_at=CASE WHEN date(p.revision_1_at)=date(s.vintage_at)
                               THEN p.revision_1_at ELSE s.vintage_at END,
            revised_released_at=CASE WHEN p.final_revision_value IS NOT s.value
                                    THEN s.vintage_at ELSE p.revised_released_at END
        FROM single s WHERE p.metric_id=s.metric_id AND p.reference_period=s.reference_period
          AND (p.revision_1_value IS NOT s.value OR p.final_revision_value IS NOT s.value
               OR p.revision_1_at IS NULL)
        RETURNING metric_id
    """).fetchall()
    return len(snapshots), len(aligned)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    ddl = subprocess.check_output([
        "node", "-p", "require('./src/db/release-vintages.ts').metricPeriodValuesSql",
    ], cwd=ROOT, text=True).strip()
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=rw", uri=True, timeout=30)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        snapshots, aligned = consolidate(db, ddl)
        single_count, mismatch_count = db.execute(f"""
            WITH single AS ({SINGLE_REVISIONS})
            SELECT count(*),coalesce(sum(p.revision_1_value IS NOT p.final_revision_value),0)
            FROM single JOIN metric_period_values p USING(metric_id,reference_period)
        """).fetchone()
        if mismatch_count or db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("Consolidated revision history failed verification")
        if db.execute("PRAGMA foreign_key_check(metric_period_values)").fetchone():
            raise RuntimeError("Consolidated release history has invalid metric references")
        if args.dry_run:
            db.rollback()
        print(f"{'Dry run' if args.dry_run else 'Migrated'}: {single_count} single-revision periods match, "
              f"{snapshots} later snapshots recorded, {aligned} periods aligned.")


if __name__ == "__main__":
    main()
