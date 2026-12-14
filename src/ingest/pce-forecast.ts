import { spawn } from 'node:child_process';
import { getClient } from '../db';

let running = false;
let lastAttempt = 0;

/** Independent from release dispatch: slow sources cannot block other releases. */
export async function refreshPceForecast() {
  if (running || Date.now() - lastAttempt < 60_000) return;
  running = true;
  lastAttempt = Date.now();
  try {
    await new Promise<void>((resolve, reject) => {
      const child = spawn(process.env.PYTHON_EXECUTABLE || 'python', ['pce_model/live_service.py'], {
        cwd: process.cwd(), env: process.env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
      });
      let output = '';
      child.stdout.on('data', chunk => { output = (output + chunk).slice(-4000); });
      // Python emits a sanitized operational status; do not forward request URLs.
      child.stderr.on('data', () => {});
      const timer = setTimeout(() => { child.kill(); reject(new Error('PCE capture cycle timed out')); }, 540_000);
      child.once('error', error => { clearTimeout(timer); reject(error); });
      child.once('exit', code => {
        clearTimeout(timer);
        if (code === 0) { if (output.trim()) console.log('[pce-forecast]', output.trim()); resolve(); }
        else reject(new Error(`PCE capture cycle exited ${code}; inspect forecast status in the database`));
      });
    });
  } catch (error) {
    console.error('[pce-forecast]', error instanceof Error ? error.message : 'Capture failed');
  } finally { running = false; }
}

export async function readPceForecast(runId?: number, client = getClient()) {
  const exists = await client.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pce_forecast_status'");
  if (!exists.rows.length) return { status: { state: 'initializing', message: 'Preparing the PCE input capture contract.' }, run: null, history: [] };
  const states = await client.execute('SELECT status_json FROM pce_forecast_status WHERE id=1');
  const status = states.rows[0] ? JSON.parse(String(states.rows[0].status_json)) : { state: 'initializing' };
  const selection = runId ? { sql: 'id=?', args: [runId] } : status.targetMonth ? { sql: 'target_month=?', args: [status.targetMonth] } : { sql: '1=1', args: [] };
  const rows = await client.execute({ sql: `SELECT id,target_month,model_id,model_hash,input_hash,created_at,release_at,result_json,inputs_json FROM pce_forecast_runs WHERE ${selection.sql} ORDER BY id DESC LIMIT 1`, args: selection.args });
  const row = rows.rows[0];
  const history = await client.execute('SELECT id,target_month,model_id,created_at,release_at FROM pce_forecast_runs ORDER BY id DESC LIMIT 24');
  let run = null;
  if (row) {
    const outcomes = await client.execute({ sql: 'SELECT outcome_json FROM pce_forecast_outcomes WHERE run_id=?', args: [Number(row.id)] });
    const previous = new Date(`${String(row.target_month).slice(0, 7)}-01T00:00:00Z`);
    previous.setUTCMonth(previous.getUTCMonth() - 1);
    const inputs = JSON.parse(String(row.inputs_json)) as Array<{ period: string }>;
    run = { id: Number(row.id), createdAt: row.created_at, releaseAt: row.release_at, modelHash: row.model_hash, inputHash: row.input_hash,
      result: JSON.parse(String(row.result_json)), inputCount: inputs.length,
      inputs: inputs.filter(point => point.period >= previous.toISOString().slice(0, 10)),
      outcome: outcomes.rows[0] ? JSON.parse(String(outcomes.rows[0].outcome_json)) : null };
    if (runId || !status.targetMonth) {
      status.state = run.outcome ? 'evaluated' : 'saved-forecast';
      status.targetMonth = row.target_month;
      status.releaseAt = row.release_at;
      status.modelId = row.model_id;
      status.modelHash = row.model_hash;
      status.readiness = run.result.readiness;
      status.message = run.outcome ? 'Saved pre-release forecast and the subsequently captured official BEA outcome.' : 'Saved forecast; this does not create a new prediction after publication.';
    }
  }
  return { status, run, history: history.rows };
}
