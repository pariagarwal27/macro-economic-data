"""Round the integrated DB directly from matching full-precision source rows."""
from contextlib import closing
from pathlib import Path
import sqlite3

DATA = Path(__file__).resolve().parents[1] / "data"
TARGET = DATA / "macro-with-release-history.db"
NUMERIC = {"REAL", "FLOAT", "DOUBLE", "DOUBLE PRECISION", "NUMERIC", "DECIMAL"}


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


def schema(db, database, table):
    return db.execute(f"PRAGMA {database}.table_info({identifier(table)})").fetchall()


def main():
    with closing(sqlite3.connect(TARGET.as_uri() + "?mode=rw", uri=True, timeout=30)) as db:
        db.execute("ATTACH DATABASE ? AS original", ((DATA / "macro-original-before-release-history.db").as_uri() + "?mode=ro",))
        db.execute("ATTACH DATABASE ? AS history", ((DATA / "dashboard-release-history.db").as_uri() + "?mode=ro",))
        db.execute("BEGIN IMMEDIATE")
        with db:
            triggers = db.execute("""SELECT name,sql FROM sqlite_master WHERE type='trigger'
                AND (name GLOB 'mirror_current_observation_*' OR name GLOB 'capture_release_history_*')""").fetchall()
            assert len(triggers) == 4
            for name, _ in triggers:
                db.execute(f"DROP TRIGGER {identifier(name)}")
            stats = {"numeric_values": 0, "matched_original_values": 0, "corrected_double_rounding": 0, "rounded_other_values": 0}
            tables = db.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
            for (table,) in tables:
                columns = schema(db, "main", table)
                keys = [row[1] for row in sorted(columns, key=lambda row: row[5]) if row[5]]
                numeric = [row[1] for row in columns if row[2].upper().split("(")[0] in NUMERIC]
                if not numeric:
                    continue
                source = "original" if schema(db, "original", table) else "history"
                source_columns = {row[1] for row in schema(db, source, table)}
                # For integer IDs, also match the record's identity and vintage.
                identity = {
                    "observations": ("metric_id", "date", "released_at", "vintage_date"),
                    "releases": ("metric_id", "period_date", "released_at", "notes"),
                    "source_release_records": ("metric_id", "reference_period", "released_at", "notes"),
                    "calendar_events": ("source", "country", "event_name", "released_at", "imported_at"),
                    "nfp_forecast_runs": ("as_of", "target_month"),
                    "nfp_direction_runs": ("as_of", "target_month"),
                }.get(table, ())
                common = keys + sorted(set(identity) & source_columns & {row[1] for row in columns})
                relate = " AND ".join(f's.{identifier(key)} IS t.{identifier(key)}' for key in common)
                table_sql = identifier(table)
                for column in numeric:
                    col = identifier(column)
                    stats["numeric_values"] += db.execute(f"SELECT count(*) FROM {table_sql} WHERE typeof({col})='real'").fetchone()[0]
                    # The integrated revised value follows the dashboard observation below.
                    if table == "metric_period_values" and column in {"final_revision_value", "source_raw_value"}:
                        continue
                    if keys and {column, *keys}.issubset(source_columns):
                        field = f"s.{col}"
                        if table == "metric_period_values" and column in {"consensus_value", "first_release_value"}:
                            field = f"""CASE
                                WHEN t.metric_id='us-initial-claims' AND abs(s.{col})<10000 THEN s.{col}*1000
                                WHEN t.metric_id='us-continuing-claims' AND abs(s.{col})<100000 THEN s.{col}*1000
                                ELSE s.{col} END"""
                        # Compatibility protects corrections and live values that differ
                        # from the retained source. It also makes this safe to rerun.
                        compatible = f"(t.{col} IS {field} OR t.{col}=round({field},1) OR t.{col}=round(round({field},2),1) OR t.{col}=round({field},2))"
                        predicate = f"{relate} AND typeof(t.{col})='real' AND {field} IS NOT NULL AND {compatible}"
                        matched, double = db.execute(f"""SELECT count(*),coalesce(sum(
                            t.{col}=round(round({field},2),1) AND t.{col}<>round({field},1)),0)
                            FROM main.{table_sql} t JOIN {source}.{table_sql} s ON {predicate}""").fetchone()
                        stats["matched_original_values"] += matched
                        stats["corrected_double_rounding"] += double
                        db.execute(f"""UPDATE main.{table_sql} AS t SET {col}=round({field},1)
                            FROM {source}.{table_sql} s WHERE {predicate} AND t.{col}<>round({field},1)""")
                    stats["rounded_other_values"] += db.execute(f"""UPDATE main.{table_sql} SET {col}=round({col},1)
                        WHERE typeof({col})='real' AND {col}<>round({col},1)""").rowcount
            db.execute("""UPDATE metric_period_values AS p SET final_revision_value=o.value, source_raw_value=o.raw_value
                FROM observations o WHERE o.is_latest=1 AND o.metric_id=p.metric_id AND o.date=p.reference_period
                AND (p.final_revision_value IS NOT o.value OR p.source_raw_value IS NOT o.raw_value)""")
            for _, ddl in triggers:
                db.execute(ddl)
            assert not db.execute("""SELECT 1 FROM observations o JOIN metric_period_values p
                ON p.metric_id=o.metric_id AND p.reference_period=o.date
                WHERE o.is_latest=1 AND o.value IS NOT p.final_revision_value LIMIT 1""").fetchone()
            for (table,) in tables:
                for _, column, kind, *_ in schema(db, "main", table):
                    if kind.upper().split("(")[0] not in NUMERIC:
                        continue
                    col = identifier(column)
                    assert not db.execute(f"""SELECT 1 FROM {identifier(table)}
                        WHERE typeof({col})='real' AND {col}<>round({col},1) LIMIT 1""").fetchone(), (table, column)
            assert db.execute("PRAGMA main.integrity_check").fetchone() == ("ok",)
        print(stats)


if __name__ == "__main__":
    main()
