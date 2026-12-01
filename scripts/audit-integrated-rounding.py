"""Compare dashboard period values with a single rounding of retained source data."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import csv
import json
import sqlite3

DATA = Path(__file__).resolve().parents[1] / "data"
FILES = {
    "main": "macro-with-release-history.db",
    "original": "macro-original-before-release-history.db",
    "macro": "macro.db",
    "history": "dashboard-release-history.db",
}
FIELDS = ("consensus_value", "first_release_value", "final_revision_value")


def uri(key):
    return (DATA / FILES[key]).as_uri() + "?mode=ro"


def observations(db, namespace):
    return {row["id"]: row for row in db.execute(f"SELECT * FROM {namespace}.observations")}


def identity(row):
    return tuple(row[key] for key in ("metric_id", "date", "released_at", "vintage_date"))


def archive_values(db):
    results = defaultdict(lambda: defaultdict(set))
    for (table,) in db.execute("SELECT name FROM main.sqlite_master WHERE name GLOB 'user_*' AND type='table'"):
        cols = {row[1] for row in db.execute(f'PRAGMA main.table_info("{table}")')}
        if not {"metric_id", "raw_json", "reference_period"}.issubset(cols):
            continue
        for mid, period, payload in db.execute(f'''SELECT metric_id,reference_period,raw_json
            FROM "{table}" WHERE metric_id IS NOT NULL'''):
            try:
                row = json.loads(payload)
            except (ValueError, TypeError):
                continue
            if not isinstance(row, dict) or not isinstance(row.get("releasedate"), str):
                continue
            key = (mid, period, row["releasedate"][:10])
            for field, name in zip(FIELDS[:2], ("estimates", "actual")):
                value = row.get(name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    results[key][field].add(value)
    return results


def claims_units(mid, value):
    if value is None:
        return None
    if (mid == "us-initial-claims" and abs(value) < 10000) or (
        mid == "us-continuing-claims" and abs(value) < 100000
    ):
        return value * 1000
    return value


def write_csv(path, columns, records):
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(records)


def main():
    with closing(sqlite3.connect(uri("main"), uri=True)) as db:
        db.row_factory = sqlite3.Row
        for key in ("original", "macro", "history"):
            db.execute(f"ATTACH DATABASE ? AS {key}", (uri(key),))
        db.execute("BEGIN")
        db.execute("PRAGMA query_only=ON")
        known = {(row["metric_id"], row["reference_period"]): row
                 for row in db.execute("SELECT *, revised_value AS final_revision_value FROM history.metric_period_values")}
        current_observations = observations(db, "main")
        retained_observations = {key: observations(db, key) for key in ("original", "macro")}
        incoming = {}
        if db.execute("SELECT 1 FROM main.sqlite_master WHERE name='incoming_observation_precision'").fetchone():
            incoming = {row["observation_id"]: row for row in db.execute("SELECT * FROM incoming_observation_precision")}
        archives = archive_values(db)
        counts = defaultdict(Counter)
        groups = defaultdict(Counter)
        discrepancies = []
        checked = Counter()
        # Also inspect all numeric columns for precision beyond the requested one decimal.
        precision = []
        for (table,) in db.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            for _, column, kind, *_ in db.execute(f'PRAGMA main.table_info("{table}")'):
                if kind.upper().split("(")[0] not in {"REAL", "FLOAT", "DOUBLE", "DOUBLE PRECISION", "NUMERIC", "DECIMAL"}:
                    continue
                n = db.execute(f'''SELECT count(*) FROM "{table}" WHERE typeof("{column}")='real'
                                    AND "{column}"<>round("{column}",1)''').fetchone()[0]
                if n:
                    precision.append({"table": table, "column": column, "values": n})
        precision_metrics = [dict(row) for row in db.execute("""
            SELECT m.region,m.id AS metric_id,m.name AS metric,count(*) AS final_revision_values
            FROM metric_period_values p JOIN metrics m ON m.id=p.metric_id
            WHERE p.final_revision_value<>round(p.final_revision_value,1)
            GROUP BY m.region,m.id,m.name ORDER BY m.region,m.name
        """)]
        empty_metrics = [dict(row) for row in db.execute("""
            SELECT m.region,m.id AS metric_id,m.name AS metric FROM metrics m
            WHERE NOT EXISTS (SELECT 1 FROM metric_period_values p WHERE p.metric_id=m.id AND
              (p.consensus_value IS NOT NULL OR p.first_release_value IS NOT NULL OR p.final_revision_value IS NOT NULL))
            ORDER BY m.region,m.name
        """)]
        rows = db.execute("""SELECT p.*,m.region,m.name FROM metric_period_values p
                              JOIN metrics m ON m.id=p.metric_id ORDER BY m.region,m.id,p.reference_period""")
        for row in rows:
            mid, period, region, name = (row[key] for key in ("metric_id", "reference_period", "region", "name"))
            key = (region, mid, name)
            reference_id = "us-retail-sales" if mid == "us-retail-sales-total" else mid
            retained = known.get((mid, period))
            release_source = known.get((reference_id, period))
            for field in FIELDS:
                stored = row[field]
                if stored is None:
                    counts[region]["blank_" + field] += 1
                    continue
                expected = None
                source = ""
                reason = ""
                comparison = None
                if field == "final_revision_value":
                    obs = current_observations.get(row["source_observation_id"])
                    if obs:
                        for namespace, records in retained_observations.items():
                            prior = records.get(obs["id"])
                            if prior and identity(prior) == identity(obs):
                                expected, source = prior["value"], FILES[namespace]
                                break
                    if expected is None and retained and retained[field] is not None and (
                        row["revised_released_at"], row["revised_vintage_date"]
                    ) == (retained["revised_released_at"], retained["revised_vintage_date"]):
                        expected, source = retained[field], FILES["history"]
                    if expected is None and release_source and release_source["first_release_value"] is not None and (
                        row["revised_vintage_date"] is None
                        and row["revised_released_at"] is not None
                        and row["revised_released_at"] == row["first_release_at"] == release_source["first_release_at"]
                    ):
                        expected = claims_units(mid, release_source["first_release_value"])
                        source = "Original first print used to initialize the latest known value"
                    if expected is None and mid == "us-cpi-mom" and period in {"2026-09-01", "2026-10-01"} and row["revised_vintage_date"] == "bls-bulletin-2026-11-10":
                        expected = 0.6 if period == "2026-09-01" else 0.4
                        source = "https://www.bls.gov/news.release/archives/cpi_11102026.htm"
                    incoming_row = incoming.get(row["source_observation_id"])
                    if expected is None and incoming_row and (
                        incoming_row["metric_id"], incoming_row["period"], incoming_row["released_at"], incoming_row["vintage_date"]
                    ) == (mid, period, row["revised_released_at"], row["revised_vintage_date"]):
                        expected = float(incoming_row["original_value"])
                        source = incoming_row["basis"]
                    if expected is None:
                        reason = "No original with the same observation identity or release vintage"
                        comparison = retained[field] if retained else None
                else:
                    metadata = ("consensus_source", "consensus_captured_at") if field == "consensus_value" else ("first_release_at",)
                    if release_source and release_source[field] is not None and all(row[col] == release_source[col] for col in metadata):
                        expected = claims_units(mid, release_source[field])
                        source = FILES["history"]
                    elif row["first_release_at"]:
                        candidates = archives[(reference_id, period, row["first_release_at"][:10])][field]
                        if len(candidates) == 1:
                            expected, = candidates
                            expected = claims_units(mid, expected)
                            source = "Archived upload with matching metric, period and release day"
                        elif len(candidates) > 1:
                            reason = "Archived uploads disagree on the value for the same release day"
                    if expected is None:
                        reason = reason or "No retained release or forecast with matching provenance"
                        comparison = release_source[field] if release_source else None
                rounded = db.execute("SELECT round(?,1)", (expected,)).fetchone()[0] if expected is not None else None
                status = "unverified" if rounded is None else "match" if stored == rounded else "mismatch"
                counts[region][status] += 1
                groups[key][f"{field}_{status}"] += 1
                checked[field, status] += 1
                if status != "match":
                    discrepancies.append(dict(region=region, metric_id=mid, metric=name, period=period,
                                              field=field, stored=stored, source_value=expected,
                                              rounded_source=rounded, status=status, source=source,
                                              other_vintage_value=comparison, reason=reason))
        assert db.execute("PRAGMA main.integrity_check").fetchone()[0] == "ok"
        assert db.execute("""SELECT count(*) FROM observations o LEFT JOIN metric_period_values p
            ON o.metric_id=p.metric_id AND o.date=p.reference_period
            WHERE o.is_latest=1 AND o.value IS NOT p.final_revision_value""").fetchone()[0] == 0
    out = DATA / "reports" / "integrated-rounding-audit"
    out.mkdir(parents=True, exist_ok=True)
    metrics = []
    for (region, mid, name), tallies in sorted(groups.items()):
        mismatch = sum(tallies[f"{field}_mismatch"] for field in FIELDS)
        unverified = sum(tallies[f"{field}_unverified"] for field in FIELDS)
        counts[region]["metrics_with_populated_values"] += 1
        counts[region]["metrics_with_mismatches"] += bool(mismatch)
        counts[region]["metrics_with_unverified_values"] += bool(unverified)
        if mismatch or unverified:
            metrics.append(dict(region=region, metric_id=mid, metric=name,
                                mismatches=mismatch, unverified=unverified, **tallies))
    write_csv(out / "metrics.csv", ["region", "metric_id", "metric", "mismatches", "unverified"] +
              [f"{field}_{status}" for field in FIELDS for status in ("match", "mismatch", "unverified")], metrics)
    write_csv(out / "periods.csv", list(discrepancies[0]) if discrepancies else
              ["region", "metric_id", "metric", "period", "status"], discrepancies)
    write_csv(out / "extra-precision-metrics.csv", ["region", "metric_id", "metric", "final_revision_values"], precision_metrics)
    lines = ["# Integrated database rounding audit", "",
             "The audit compares populated consensus, first release, and revised values with one rounding of a retained source value. "
             "A different or missing release vintage is unverified. Blank fields are excluded.", ""]
    for region, label in (("US", "United States"), ("UK", "United Kingdom"), ("EA", "Euro area")):
        lines.extend([f"## {label}", "", "| Metric | ID | Source mismatches | Unverified values |",
                      "|---|---|---:|---:|"])
        lines.extend(f"| {m['metric']} | {m['metric_id']} | {m['mismatches']} | {m['unverified']} |"
                     for m in metrics if m["region"] == region)
        lines.extend(["", "Revised values with more than one decimal:", ""])
        entries = [m for m in precision_metrics if m["region"] == region]
        lines.extend(f"- {m['metric']} (`{m['metric_id']}`): {m['final_revision_values']}" for m in entries)
        if not entries:
            lines.append("None.")
        lines.extend(["", "Metrics with no populated values to compare:", ""])
        empty = [m for m in empty_metrics if m["region"] == region]
        lines.extend(f"- {m['metric']} (`{m['metric_id']}`)" for m in empty)
        if not empty:
            lines.append("None.")
        lines.append("")
    (out / "metrics-by-country.md").write_text("\n".join(lines), encoding="utf-8")
    summary = dict(audited_at=datetime.now(timezone.utc).isoformat(), countries=counts,
                   by_field={field: {status: checked[field, status] for status in ("match", "mismatch", "unverified")} for field in FIELDS},
                   remaining_extra_precision=precision, extra_precision_metrics=precision_metrics,
                   metrics_without_populated_values=empty_metrics)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    for metric in metrics:
        if metric["mismatches"]:
            print(metric["region"], metric["metric_id"], metric["mismatches"], metric["unverified"])


if __name__ == "__main__":
    main()
