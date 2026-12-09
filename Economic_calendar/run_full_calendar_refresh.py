import os
import subprocess
import sys
import sqlite3
import json
import re
from datetime import datetime, timezone


FETCHER_SCRIPTS = [
    "fetch_bea_calendar.py",
    "fetch_boe_calendar.py",
    "fetch_census_retail_calendar.py",
    "fetch_ecb_calendar.py",
    "fetch_eurostat_calendar.py",
    "fetch_fred_calendar.py",
    "fetch_nyfed_sce_philly_spf_calendar.py",
    "fetch_ons_calendar.py",
    "fetch_special_us_macro_calendar_v2.py",
    "fetch_pmi_calendar.py",
]

FETCHER_OUTPUT_FILES = {
    "fetch_bea_calendar.py": "bea_fetch_results.json",
    "fetch_boe_calendar.py": "boe_fetch_results.json",
    "fetch_census_retail_calendar.py": "census_retail_fetch_results.json",
    "fetch_ecb_calendar.py": "ecb_fetch_results.json",
    "fetch_eurostat_calendar.py": "eurostat_fetch_results.json",
    "fetch_fred_calendar.py": "fred_bls_release_dates.json",
    "fetch_nyfed_sce_philly_spf_calendar.py": "nyfed_sce_philly_spf_fetch_results.json",
    "fetch_ons_calendar.py": "ons_fetch_results.json",
    "fetch_special_us_macro_calendar_v2.py": "special_us_macro_fetch_results.json",
    "fetch_pmi_calendar.py": "pmi_calendar_fetch_results.json",
}

MERGE_SCRIPT = "merge_all_calendars.py"
LOAD_SCRIPT = os.path.join("db", "load_calendar_to_db.py")
DB_PATH = os.environ.get("CALENDAR_DB_PATH", "economic_calendar.db")


def run_script(script, extra_env=None):
    start = datetime.now()

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if extra_env:
        env.update(extra_env)

    result = subprocess.run(
        [sys.executable, script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        env=env,
    )

    seconds = (datetime.now() - start).total_seconds()
    ok = result.returncode == 0
    err = result.stderr[-4000:] if not ok else ""

    return ok, seconds, result.stdout, err


def save_refresh_status(attempt_at, status, *, last_success_at=None, error=None,
                        failed_fetchers=None, source_error_count=0):
    """Keep refresh health beside the calendar snapshot used by the API."""
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS calendar_refresh_status (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                last_attempt_at TEXT NOT NULL,
                last_success_at TEXT,
                status TEXT NOT NULL,
                last_error TEXT,
                failed_fetchers_json TEXT NOT NULL,
                source_error_count INTEGER NOT NULL
            )
        """)
        previous = conn.execute(
            "SELECT last_success_at FROM calendar_refresh_status WHERE singleton = 1"
        ).fetchone()
        recorded_success = last_success_at or (previous[0] if previous else None)
        conn.execute("""
            INSERT INTO calendar_refresh_status (
                singleton, last_attempt_at, last_success_at, status, last_error,
                failed_fetchers_json, source_error_count
            ) VALUES (1, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(singleton) DO UPDATE SET
                last_attempt_at = excluded.last_attempt_at,
                last_success_at = excluded.last_success_at,
                status = excluded.status,
                last_error = excluded.last_error,
                failed_fetchers_json = excluded.failed_fetchers_json,
                source_error_count = excluded.source_error_count
        """, (
            attempt_at,
            recorded_success,
            status,
            error,
            json.dumps(failed_fetchers or []),
            source_error_count,
        ))
        conn.commit()
    finally:
        conn.close()


def read_previous_refresh_status():
    """Return the prior failed-fetcher list so a retry can target only those sources."""
    conn = sqlite3.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT status, failed_fetchers_json, source_error_count "
            "FROM calendar_refresh_status WHERE singleton = 1"
        ).fetchone()
    except sqlite3.OperationalError:
        return None, [], 0
    finally:
        conn.close()

    if not row:
        return None, [], 0
    try:
        failed_fetchers = json.loads(row[1] or "[]")
    except (TypeError, json.JSONDecodeError):
        failed_fetchers = []
    if not isinstance(failed_fetchers, list):
        failed_fetchers = []
    failed_fetchers = [name for name in failed_fetchers if isinstance(name, str)]
    return row[0], failed_fetchers, int(row[2] or 0)


def safe_error(value):
    message = str(value)
    for key in ("FRED_API_KEY", "BEA_API_KEY", "BLS_API_KEY", "CENSUS_API_KEY"):
        secret = os.environ.get(key)
        if secret and len(secret) > 6:
            message = message.replace(secret, "[redacted]")
    message = re.sub(
        r"(?i)((?:api_key|registrationkey|token|apikey)=)[^&\s]+",
        r"\1[redacted]",
        message,
    )
    return message[-1000:]


def mark_refresh_failed(attempt_at, message, failed_fetchers):
    try:
        save_refresh_status(
            attempt_at,
            "failed",
            error=safe_error(message),
            failed_fetchers=failed_fetchers,
        )
    except Exception as exc:
        print(f"Could not persist calendar refresh failure status: {safe_error(exc)}")


def log_run(summary):
    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS refresh_log (
            run_time TEXT,
            script TEXT,
            ok INTEGER,
            seconds REAL,
            error TEXT
        )
    """)

    conn.executemany(
        "INSERT INTO refresh_log VALUES (?, ?, ?, ?, ?)",
        summary,
    )

    conn.commit()
    conn.close()


def try_log_run(summary):
    try:
        log_run(summary)
    except Exception as exc:
        print(f"Could not write refresh log: {safe_error(exc)}")


def verify_critical_calendar_rows():
    """Fail the refresh if the two weekly DOL claims schedules disappeared."""
    conn = sqlite3.connect(DB_PATH)
    try:
        rows = conn.execute(
            "SELECT metric_id, next_release_date, next_release_at FROM calendar WHERE metric_id IN (?, ?)",
            ("us-initial-claims", "us-continuing-claims"),
        ).fetchall()
    finally:
        conn.close()

    found = {row[0]: row for row in rows}
    required = ("us-initial-claims", "us-continuing-claims")
    missing = [rid for rid in required if rid not in found]
    if missing:
        raise RuntimeError(
            "Calendar refresh completed but required catalog release rows are missing: "
            + ", ".join(missing)
        )

    for rid in required:
        if not found[rid][1]:
            raise RuntimeError(f"Calendar row {rid} has no next_release_date")
        if not found[rid][2]:
            raise RuntimeError(f"Calendar row {rid} has no next_release_at")

    print("[VERIFY] DOL claims schedules present: us-initial-claims, us-continuing-claims")


def verify_critical_calendar_rows():
    conn = sqlite3.connect(DB_PATH)
    try:
        rows = conn.execute(
            "SELECT metric_id, next_release_date, next_release_at FROM calendar WHERE metric_id IN (?, ?)",
            ("us-initial-claims", "us-continuing-claims"),
        ).fetchall()
    finally:
        conn.close()
    found = {row[0]: row for row in rows}
    required = ("us-initial-claims", "us-continuing-claims")
    missing = [rid for rid in required if rid not in found]
    if missing:
        raise RuntimeError("Missing canonical DOL claims calendar rows: " + ", ".join(missing))
    for rid in required:
        if not found[rid][1] or not found[rid][2]:
            raise RuntimeError(f"Incomplete DOL claims calendar row: {rid}")
    print("[VERIFY] DOL claims schedules present with date and time.")


def main():
    run_time = datetime.now(timezone.utc).isoformat()
    summary = []
    failed = []
    _, previous_failures, previous_source_error_count = read_previous_refresh_status()
    retry_only_requested = os.environ.get("CALENDAR_RETRY_FAILED_ONLY") == "1"
    retry_fetchers = [script for script in FETCHER_SCRIPTS if script in previous_failures]
    retry_only = retry_only_requested and bool(retry_fetchers)
    fetchers_to_run = retry_fetchers if retry_only else FETCHER_SCRIPTS
    if retry_only:
        print("Retrying only previously failed calendar fetchers: " + ", ".join(fetchers_to_run))
    elif retry_only_requested:
        print("No saved failed fetchers were available; running the full calendar refresh.")
    try:
        save_refresh_status(
            run_time,
            "running",
            failed_fetchers=previous_failures if retry_only else [],
            source_error_count=previous_source_error_count if retry_only else 0,
        )
    except Exception as exc:
        print(f"Could not persist calendar refresh start status: {safe_error(exc)}")

    print("\n=== FETCHERS ===\n")

    for script in fetchers_to_run:

        try:
            ok, secs, output, err = run_script(script)

        except subprocess.TimeoutExpired:
            ok = False
            secs = 600
            output = ""
            err = "Timed out after 600 seconds"

        except Exception as exc:
            ok = False
            secs = 0
            output = ""
            err = str(exc)

        summary.append(
            (
                run_time,
                script,
                int(ok),
                secs,
                safe_error(err) if err else "",
            )
        )

        print(
            f"[{'OK' if ok else 'FAILED'}] "
            f"{script} ({secs:.1f}s)"
        )

        if not ok:
            failed.append(script)
            if output:
                print(output[-4000:])
            if err:
                print(safe_error(err))

    if len(failed) == len(fetchers_to_run):
        print("\n=== REFRESH FAILED ===")
        print("All calendar fetchers failed; the existing calendar was left unchanged.")
        mark_refresh_failed(run_time, "All calendar fetchers failed.", failed)
        try_log_run(summary)
        return 1

    failed_outputs = [FETCHER_OUTPUT_FILES[script] for script in failed]
    for script, output_file in zip(failed, failed_outputs):
        print(f"[WARN] {script} failed; excluding {output_file} and retaining its last confirmed calendar dates.")

    print("\n=== MERGE ===\n")

    try:
        ok, secs, output, err = run_script(
            MERGE_SCRIPT,
            {"CALENDAR_SKIP_SOURCE_FILES": json.dumps(failed_outputs)},
        )

    except subprocess.TimeoutExpired:
        ok = False
        secs = 600
        output = ""
        err = "Timed out after 600 seconds"

    except Exception as exc:
        ok = False
        secs = 0
        output = ""
        err = str(exc)

    summary.append(
        (
            run_time,
            MERGE_SCRIPT,
            int(ok),
            secs,
                safe_error(err) if err else "",
        )
    )

    print(
        f"[{'OK' if ok else 'FAILED'}] "
        f"{MERGE_SCRIPT} ({secs:.1f}s)"
    )

    if not ok:
        if err:
            print(safe_error(err))
        mark_refresh_failed(run_time, "Calendar source merge failed: " + safe_error(err), failed)
        try_log_run(summary)
        return 1

    print("\n=== DATABASE LOAD ===\n")

    try:
        ok, secs, output, err = run_script(LOAD_SCRIPT, {
            # Retry-only merges contain cached outputs from untouched sources.
            # They must not undo an intervening hourly DMP schedule correction.
            'CALENDAR_PRESERVE_DMP_SCHEDULES': '1' if retry_only and 'fetch_boe_calendar.py' not in fetchers_to_run else '0',
        })

    except subprocess.TimeoutExpired:
        ok = False
        secs = 600
        output = ""
        err = "Timed out after 600 seconds"

    except Exception as exc:
        ok = False
        secs = 0
        output = ""
        err = str(exc)

    summary.append(
        (
            run_time,
            LOAD_SCRIPT,
            int(ok),
            secs,
                safe_error(err) if err else "",
        )
    )

    print(
        f"[{'OK' if ok else 'FAILED'}] "
        f"{LOAD_SCRIPT} ({secs:.1f}s)"
    )

    if not ok:
        if err:
            print(safe_error(err))
        mark_refresh_failed(run_time, "Calendar database load failed: " + safe_error(err), failed)
        try_log_run(summary)
        return 1

    try:
        verify_critical_calendar_rows()
    except Exception as exc:
        print("\n=== CALENDAR VERIFICATION FAILED ===")
        print(safe_error(exc))
        summary.append((run_time, "verify_critical_calendar_rows", 0, 0, safe_error(exc)))
        mark_refresh_failed(run_time, "Calendar verification failed: " + safe_error(exc), failed)
        try_log_run(summary)
        return 1

    with open("all_calendar_results.json", encoding="utf-8") as merged_file:
        merged_payload = json.load(merged_file)
    source_error_count = sum(
        1 for metric in merged_payload.get("metrics", [])
        if metric.get("release_status") == "source_error"
    )
    partial = bool(failed or source_error_count)
    save_refresh_status(
        run_time,
        "partial" if partial else "success",
        last_success_at=datetime.now(timezone.utc).isoformat(),
        failed_fetchers=failed,
        source_error_count=source_error_count,
    )
    summary.append((run_time, "verify_critical_calendar_rows", 1, 0, ""))
    try_log_run(summary)

    print("\n=== REFRESH COMPLETE ===")
    if partial:
        print(f"Refresh completed with partial coverage: {len(failed)} fetcher(s) failed and {source_error_count} metric(s) have source errors.")
        print("Successful sources were loaded; dates from unavailable sources were retained where available.")
    else:
        print("All fetchers succeeded.")
    print("Merge succeeded.")
    print("Database load succeeded.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
