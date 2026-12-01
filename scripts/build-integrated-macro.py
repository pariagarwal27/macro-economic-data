"""Create the dashboard database from read-only snapshots of both source files."""
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TARGET = DATA / "macro-with-release-history.db"


def readonly(path):
    return path.as_uri() + "?mode=ro"


def verify(db, sql):
    result = db.execute(sql).fetchone()
    if result is not None:
        raise RuntimeError(f"Database verification failed: {sql}: {result}")


def initialize_latest_known_values(db):
    # The incoming calendar uses thousands for claims, while macro.db uses people.
    for column in ("first_release_value", "consensus_value"):
        db.execute(f"""
            UPDATE metric_period_values SET {column}=1000*{column}
            WHERE (metric_id='us-initial-claims' AND abs({column}) < 10000)
               OR (metric_id='us-continuing-claims' AND abs({column}) < 100000)
        """)
    return db.execute("""
        INSERT INTO observations(metric_id,date,value,released_at,is_latest)
        SELECT metric_id,reference_period,first_release_value,first_release_at,1
        FROM metric_period_values
        WHERE final_revision_value IS NULL AND first_release_value IS NOT NULL
          AND first_release_at IS NOT NULL
          AND NOT EXISTS (
            SELECT 1 FROM observations o WHERE o.metric_id=metric_period_values.metric_id
              AND o.date=metric_period_values.reference_period AND o.is_latest=1
          )
    """).rowcount


def main():
    if TARGET.exists():
        raise FileExistsError(f"{TARGET} already exists. It may contain live updates.")
    schema = json.loads(subprocess.check_output(
        ["node", "-e", """
          require('node:module').registerHooks({
            resolve(specifier, context, next) {
              return next(specifier === './release-vintages' ? specifier + '.ts' : specifier, context);
            }
          });
          const { releaseHistoryStatements } = require('./src/db/release-history.ts');
          const { releaseVintageStatements } = require('./src/db/release-vintages.ts');
          console.log(JSON.stringify([...releaseHistoryStatements, ...releaseVintageStatements]));
        """],
        cwd=ROOT, text=True,
    ))
    candidate = DATA / f".{TARGET.stem}-{uuid4().hex}.db"
    try:
        with closing(sqlite3.connect(readonly(DATA / "macro.db"), uri=True)) as original:
            with closing(sqlite3.connect(candidate, uri=True)) as integrated:
                original.backup(integrated)
                integrated.execute("PRAGMA journal_mode=DELETE")
                integrated.execute("PRAGMA foreign_keys=ON")
                integrated.execute("ATTACH DATABASE ? AS history", (readonly(DATA / "dashboard-release-history.db"),))
                with integrated:
                    for statement in schema:
                        integrated.execute(statement)
                    columns = ", ".join(row[1] for row in integrated.execute("PRAGMA table_info(metrics)"))
                    integrated.execute(f"""
                        INSERT OR IGNORE INTO metrics ({columns}) SELECT {columns} FROM history.metrics
                    """)
                    integrated.execute("INSERT INTO imported_release_history_metrics SELECT id FROM history.metrics")
                    for table in ("metric_period_values", "source_release_records"):
                        old_columns = [row[1] for row in integrated.execute(f"PRAGMA history.table_info({table})")]
                        columns = ", ".join("final_revision_value" if column == "revised_value" else column
                                            for column in old_columns)
                        sources = ", ".join(old_columns)
                        integrated.execute(f"INSERT INTO {table} ({columns}) SELECT {sources} FROM history.{table}")
                    for name, ddl in integrated.execute("""
                        SELECT name, sql FROM history.sqlite_master WHERE type='table'
                        AND (name GLOB 'user_*' OR name='database_metadata')
                    """).fetchall():
                        identifier = '"' + name.replace('"', '""') + '"'
                        integrated.execute(ddl)
                        integrated.execute(f"INSERT INTO {identifier} SELECT * FROM history.{identifier}")
                    # Preserve existing dashboard values on overlap. Use history to fill gaps.
                    integrated.execute("""
                        INSERT INTO observations(metric_id,date,value,raw_value,released_at,vintage_date,is_latest)
                        SELECT h.metric_id,h.reference_period,h.final_revision_value,h.source_raw_value,
                               h.revised_released_at,h.revised_vintage_date,1
                        FROM metric_period_values h
                        WHERE h.final_revision_value IS NOT NULL AND NOT EXISTS (
                            SELECT 1 FROM observations o WHERE o.metric_id=h.metric_id
                            AND o.date=h.reference_period AND o.is_latest=1
                        )
                        ON CONFLICT(metric_id,date,vintage_date) DO UPDATE SET
                            value=excluded.value, raw_value=excluded.raw_value,
                            released_at=excluded.released_at, is_latest=1
                    """)
                    integrated.execute("""
                        INSERT INTO metric_period_values(metric_id,reference_period,final_revision_value,
                            revised_released_at,revised_vintage_date,source_raw_value,source_observation_id)
                        SELECT metric_id,date,value,released_at,vintage_date,raw_value,id
                        FROM observations WHERE is_latest=1
                        ON CONFLICT(metric_id,reference_period) DO UPDATE SET
                            final_revision_value=excluded.final_revision_value,
                            revised_released_at=excluded.revised_released_at,
                            revised_vintage_date=excluded.revised_vintage_date,
                            source_raw_value=excluded.source_raw_value,
                            source_observation_id=excluded.source_observation_id
                    """)
                    verify(integrated, """
                        SELECT h.metric_id,h.reference_period FROM history.metric_period_values h
                        LEFT JOIN metric_period_values p USING(metric_id,reference_period)
                        WHERE p.metric_id IS NULL OR p.first_release_value IS NOT h.first_release_value
                            OR p.consensus_value IS NOT h.consensus_value LIMIT 1
                    """)
                    initialize_latest_known_values(integrated)
                    verify(integrated, """
                        SELECT p.metric_id,p.reference_period FROM metric_period_values p
                        LEFT JOIN observations o ON o.metric_id=p.metric_id
                          AND o.date=p.reference_period AND o.is_latest=1
                        WHERE p.final_revision_value IS NOT o.value LIMIT 1
                    """)
                if integrated.execute("PRAGMA main.integrity_check").fetchone() != ("ok",):
                    raise RuntimeError("Integrated database failed integrity check")
                print(integrated.execute("""
                    SELECT COUNT(*), COUNT(final_revision_value), COUNT(first_release_value), COUNT(consensus_value)
                    FROM metric_period_values
                """).fetchone(), "(periods, revised, first releases, consensus)")
        if TARGET.exists():
            raise FileExistsError(TARGET)
        if os.name == "nt":
            candidate.rename(TARGET)
        else:
            os.link(candidate, TARGET)
    finally:
        candidate.unlink(missing_ok=True)
    print(TARGET)


if __name__ == "__main__":
    main()
