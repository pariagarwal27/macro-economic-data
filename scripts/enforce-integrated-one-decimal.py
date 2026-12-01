"""Repair confirmed CPI differences and enforce one-decimal storage on the integrated DB."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

DATA = Path(__file__).resolve().parents[1] / "data"
TARGET = DATA / "macro-with-release-history.db"
SOURCE = DATA / "dashboard-release-history.db"
CPI = ("us-cpi-education-communication", "us-cpi-food-beverages", "us-cpi-recreation")
TYPES = {"REAL", "FLOAT", "DOUBLE", "DOUBLE PRECISION", "NUMERIC", "DECIMAL"}


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


def stored_value(column):
    return f"CASE WHEN typeof({column})='real' THEN round({column},1) ELSE {column} END"


def fractional(column):
    return f"(typeof({column})='real' AND {column}<>round({column},1))"


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS incoming_observation_precision (
        observation_id INTEGER PRIMARY KEY, metric_id TEXT NOT NULL, period TEXT NOT NULL,
        released_at TEXT, vintage_date TEXT, original_value TEXT NOT NULL,
        original_raw_value TEXT, basis TEXT NOT NULL
    )""")
    # These unrounded values were still present from the latest provider refresh.
    archived = db.execute(f"""
        INSERT OR IGNORE INTO incoming_observation_precision
        SELECT id,metric_id,date,released_at,vintage_date,CAST(value AS TEXT),
               CAST(raw_value AS TEXT),'Retained unrounded refresh value'
        FROM observations WHERE is_latest=1 AND vintage_date LIKE 'revision-%'
          AND {fractional('value')}
    """).rowcount
    mirrors = db.execute("""SELECT name,sql,tbl_name FROM sqlite_master WHERE type='trigger'
        AND (name GLOB 'mirror_current_observation_*' OR name GLOB 'capture_release_history_*')""").fetchall()
    assert len(mirrors) == 4
    for name, _, _ in mirrors:
        db.execute(f"DROP TRIGGER {identifier(name)}")
    repair = db.execute("""
        SELECT o.id, o.metric_id, o.date, h.revised_value, h.source_raw_value
        FROM metric_period_values p
        JOIN history.metric_period_values h USING(metric_id,reference_period)
        JOIN observations o ON o.id=p.source_observation_id AND o.is_latest=1
           AND o.metric_id=p.metric_id AND o.date=p.reference_period
        WHERE p.metric_id IN (?,?,?) AND h.revised_value IS NOT NULL
          AND p.revised_released_at IS h.revised_released_at
          AND p.revised_vintage_date IS h.revised_vintage_date
          AND p.final_revision_value<>round(h.revised_value,1)
    """, CPI).fetchall()
    # Every repaired value must come from the same retained series, period and vintage.
    for observation_id, _, _, value, raw in repair:
        db.execute("""UPDATE observations SET value=round(?,1),raw_value=COALESCE(round(?,1),raw_value)
                      WHERE id=?""", (value, raw, observation_id))
    tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    specs = []
    updated = 0
    for (table,) in tables:
        columns = db.execute(f"PRAGMA table_info({identifier(table)})").fetchall()
        numbers = [identifier(row[1]) for row in columns if row[2].upper().split("(")[0] in TYPES]
        if not numbers:
            continue
        keys = [identifier(row[1]) for row in columns if row[5]]
        assert keys, table
        specs.append((table, numbers, keys))
        assignments = ", ".join(f"{col}={stored_value(col)}" for col in numbers)
        where = " OR ".join(fractional(col) for col in numbers)
        updated += db.execute(f"UPDATE {identifier(table)} SET {assignments} WHERE {where}").rowcount
    db.execute("""UPDATE metric_period_values AS p SET final_revision_value=o.value,source_raw_value=o.raw_value
        FROM observations o WHERE o.is_latest=1 AND o.metric_id=p.metric_id AND o.date=p.reference_period
          AND (p.final_revision_value IS NOT o.value OR p.source_raw_value IS NOT o.raw_value)""")
    for _, sql, table in mirrors:
        # Match and store the normalized value even if another trigger executes first.
        columns = r"value|raw_value" if table == "observations" else (
            r"value|expected_value|prior_period_value|prior_release_value|change_vs_prior_period|change_vs_prior_release"
        )
        db.execute(re.sub(rf"(?<!round\()(?<![\w.])NEW\.({columns})\b", lambda m: f"round({m[0]},1)", sql))
    for table, numbers, keys in specs:
        # Companion source evidence uses TEXT so it is independent of the storage precision rule.
        capture = """
            INSERT INTO incoming_observation_precision
            VALUES (NEW.id,NEW.metric_id,NEW.date,NEW.released_at,NEW.vintage_date,
                    CAST(NEW.value AS TEXT),CAST(NEW.raw_value AS TEXT),'Incoming observation before rounding')
            ON CONFLICT(observation_id) DO UPDATE SET
              metric_id=excluded.metric_id,period=excluded.period,released_at=excluded.released_at,
              vintage_date=excluded.vintage_date,original_value=excluded.original_value,
              original_raw_value=excluded.original_raw_value,basis=excluded.basis;
        """ if table == "observations" else ""
        new_numbers = [f"NEW.{col}" for col in numbers]
        when = " OR ".join(fractional(col) for col in new_numbers)
        where = " AND ".join(f"{key} IS NEW.{key}" for key in keys)
        set_values = ", ".join(f"{col}={stored_value(f'NEW.{col}')}" for col in numbers)
        for suffix, event in (("insert", "INSERT"), ("update", "UPDATE OF " + ",".join(numbers))):
            trigger = identifier(f"one_decimal_{table}_{suffix}")
            db.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            db.execute(f"""CREATE TRIGGER {trigger} AFTER {event} ON {identifier(table)} WHEN {when}
                BEGIN
                  {capture}
                  UPDATE {identifier(table)} SET {set_values} WHERE {where};
                END""")
    return repair, archived, updated, specs


def verify(db, specs):
    # Exercise the actual installed triggers without leaving artificial data.
    db.execute("SAVEPOINT precision_check")
    try:
        mid, period = "us-cpi-mom", "2099-08-01"
        db.execute("""INSERT INTO observations(metric_id,date,value,raw_value,is_latest)
                      VALUES (?,?,0.6485,201.6485,1)""", (mid, period))
        db.execute("""INSERT INTO releases(metric_id,period_date,released_at,value,expected_value,notes)
                      VALUES (?,?,'2099-09-01T00:00:00Z',0.35499,0.6485,'[first-publication] precision check')""",
                   (mid, period))
        select_period = """SELECT final_revision_value,source_raw_value,first_release_value,consensus_value
                           FROM metric_period_values WHERE metric_id=? AND reference_period=?"""
        assert db.execute(select_period, (mid, period)).fetchone() == (0.6, 201.6, 0.4, 0.6)
        db.execute("UPDATE observations SET value=0.35499 WHERE metric_id=? AND date=?", (mid, period))
        assert db.execute(select_period, (mid, period)).fetchone() == (0.4, 201.6, 0.4, 0.6)
        assert db.execute("""SELECT original_value FROM incoming_observation_precision
                            WHERE metric_id=? AND period=?""", (mid, period)).fetchone() == ("0.35499",)
    finally:
        db.execute("ROLLBACK TO precision_check")
        db.execute("RELEASE precision_check")
    for table, numbers, _ in specs:
        where = " OR ".join(fractional(col) for col in numbers)
        assert not db.execute(f"SELECT 1 FROM {identifier(table)} WHERE {where} LIMIT 1").fetchone(), table
    assert not db.execute("""SELECT 1 FROM observations o LEFT JOIN metric_period_values p
        ON o.metric_id=p.metric_id AND o.date=p.reference_period
        WHERE o.is_latest=1 AND p.final_revision_value IS NOT o.value LIMIT 1""").fetchone()
    assert db.execute("PRAGMA main.integrity_check").fetchone() == ("ok",)


def main():
    with closing(sqlite3.connect(TARGET.as_uri() + "?mode=rw", uri=True, timeout=30)) as db:
        db.execute("ATTACH DATABASE ? AS history", (SOURCE.as_uri() + "?mode=ro",))
        db.execute("BEGIN IMMEDIATE")
        with db:
            repaired, archived, rounded, specs = install(db)
            verify(db, specs)
        print(f"Repaired source mismatches: {len(repaired)}; unrounded refresh values preserved: {archived}; rows rounded: {rounded}.")
        print("Precision rules installed for", len(specs), "tables.")


if __name__ == "__main__":
    main()
