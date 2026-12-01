export const UK_LABOUR_COMPONENT_IDS = [
  "uk-vacancies", "uk-vacancy-rate", "uk-vacancy-change",
  "uk-payrolled-employees-level", "uk-employment-change", "uk-payrolled-employees-annual-change",
  "uk-employment-level", "uk-employment-rate", "uk-lfs-employment-change", "uk-employee-jobs",
  "uk-inactivity-rate", "uk-inactive-persons", "uk-inactivity-change",
  "uk-inactivity-student", "uk-inactivity-family", "uk-inactivity-temporary-sick", "uk-inactivity-long-term-sick",
  "uk-inactivity-discouraged", "uk-inactivity-retired", "uk-inactivity-other",
];

type Options = { now?: () => number; ingest: (mode: "refresh", opts: {metricIds: string[]}) => Promise<{failures: {metricId:string; error:string}[]}> };
export function createUkLabourRefresh({ingest, now = Date.now}: Options) {
  let fullAt = -Infinity, retryAt = -Infinity, running = false;
  let failed: string[] = [];
  return async () => {
    const t=now();
    if (running) return;
    const full=t-fullAt >= 60*60*1000;
    if (!full && (!failed.length || t-retryAt < 10*60*1000)) return;
    const ids=full ? [...UK_LABOUR_COMPONENT_IDS] : failed;
    running=true;
    if (full) fullAt=t;
    retryAt=t;
    try { const result=await ingest("refresh", {metricIds:ids}); failed=result.failures.map(f=>f.metricId); }
    catch (error) { failed=ids; throw error; }
    finally { running=false; }
  };
}
