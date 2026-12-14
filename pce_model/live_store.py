"""Full precision, append-only observations isolated from dashboard rounding rules."""
import sqlite3
import json
import hashlib
import math
from datetime import datetime, timezone


def utc_now(): return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')


def connect(path):
    db=sqlite3.connect(str(path),timeout=30)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS pce_input_snapshots (
        id INTEGER PRIMARY KEY, series_id TEXT NOT NULL, period TEXT NOT NULL,
        value REAL NOT NULL, seasonal TEXT NOT NULL, unit TEXT NOT NULL,
        provider TEXT NOT NULL, source_url TEXT NOT NULL, published_at TEXT,
        captured_at TEXT NOT NULL, capture_kind TEXT NOT NULL, payload_hash TEXT NOT NULL,
        UNIQUE(series_id,period,captured_at,payload_hash));
      CREATE INDEX IF NOT EXISTS pce_inputs_lookup ON pce_input_snapshots(series_id,period,id DESC);
      CREATE TABLE IF NOT EXISTS pce_capture_state (
        family TEXT PRIMARY KEY, last_attempt TEXT, last_success TEXT, next_attempt TEXT, error TEXT);
      CREATE TABLE IF NOT EXISTS pce_forecast_runs (
        id INTEGER PRIMARY KEY, target_month TEXT NOT NULL, model_id TEXT NOT NULL,
        model_hash TEXT NOT NULL, input_hash TEXT NOT NULL, created_at TEXT NOT NULL,
        release_at TEXT NOT NULL, inputs_json TEXT NOT NULL, result_json TEXT NOT NULL,
        UNIQUE(target_month,model_hash,input_hash));
      CREATE TABLE IF NOT EXISTS pce_forecast_status (
        id INTEGER PRIMARY KEY CHECK(id=1), target_month TEXT, updated_at TEXT NOT NULL,
        status_json TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS pce_model_checks (
        model_hash TEXT PRIMARY KEY, checked_at TEXT NOT NULL, report_json TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS pce_forecast_outcomes (
        run_id INTEGER PRIMARY KEY, evaluated_at TEXT NOT NULL, outcome_json TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS pce_service_lease (
        id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT NOT NULL, expires_at TEXT NOT NULL);
    ''')
    return db


def capture(db, points, captured_at, capture_kind):
    inserted=0
    with db:
        db.execute('BEGIN IMMEDIATE')
        for point in points:
            if not math.isfinite(point['value']): raise ValueError('Nonfinite input')
            if len(point['period'])!=10 or point['period'][8:]!='01': raise ValueError('Invalid monthly period')
            datetime.fromisoformat(point['period'])
            digest=hashlib.sha256(json.dumps({k:point.get(k) for k in ['series_id','period','value','seasonal','unit','provider','source_url']},sort_keys=True).encode()).hexdigest()
            old=db.execute('SELECT * FROM pce_input_snapshots WHERE series_id=? AND period=? ORDER BY id DESC LIMIT 1',
                (point['series_id'],point['period'])).fetchone()
            if old and all(old[k]==point.get(k) for k in ['value','seasonal','unit','provider','source_url']): continue
            inserted+=db.execute('''INSERT OR IGNORE INTO pce_input_snapshots
                (series_id,period,value,seasonal,unit,provider,source_url,published_at,captured_at,capture_kind,payload_hash)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (point['series_id'],point['period'],point['value'],point['seasonal'],point['unit'],point['provider'],
                point['source_url'],point.get('published_at'),captured_at,capture_kind,digest)).rowcount
    return inserted


def snapshot(db, cutoff, start_period=None, source_series=None):
    conditions=''; args=[cutoff,cutoff]
    if start_period:
        conditions+=' AND period>=?';args.append(start_period)
    if source_series:
        conditions+=' AND series_id IN ('+','.join('?' for _ in source_series)+')';args.extend(source_series)
    return [dict(r) for r in db.execute('''SELECT * FROM (
        SELECT *,ROW_NUMBER() OVER(PARTITION BY series_id,period ORDER BY captured_at DESC,id DESC) rank
        FROM pce_input_snapshots WHERE julianday(captured_at)<=julianday(?)
        AND (published_at IS NULL OR julianday(published_at)<=julianday(?))'''+conditions+') WHERE rank=1',args)]


def write_status(db, value):
    with db: db.execute('INSERT INTO pce_forecast_status VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET target_month=excluded.target_month,updated_at=excluded.updated_at,status_json=excluded.status_json',
        (value.get('targetMonth'),utc_now(),json.dumps(value,allow_nan=False)))
