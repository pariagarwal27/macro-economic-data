import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fetchOecdSnapshot, OECD_UK_SERIES } from '../src/ingest/oecd';

// Read-only provider capture. This script never imports the database writer.
async function main() {
  const directory = resolve('data/reports/source-repair');
  await mkdir(directory, { recursive: true });
  const records = [];
  for (const [metricId, seriesId] of Object.entries(OECD_UK_SERIES)) {
    const snapshot = await fetchOecdSnapshot(seriesId, { observationStart: '2000-01-01' });
    const csvFile = `oecd-${metricId}.csv`;
    const jsonFile = `oecd-${metricId}.json`;
    await writeFile(resolve(directory, csvFile), snapshot.csv, 'utf8');
    const { csv: _csv, ...record } = snapshot;
    await writeFile(resolve(directory, jsonFile), JSON.stringify({ metricId, ...record }, null, 2) + '\n', 'utf8');
    records.push({ metricId, seriesId, sourceUrl: snapshot.sourceUrl, fetchedAt: snapshot.fetchedAt,
      count: snapshot.points.length, first: snapshot.points[0], latest: snapshot.points.at(-1), csvFile, jsonFile,
      publicationDate: null,
      semantics: 'Monthly OECD harmonised amplitude-adjusted index; long-term average=100; no scaling or growth transform.',
    });
  }
  await writeFile(resolve(directory, 'oecd-capture.json'), JSON.stringify(records, null, 2) + '\n', 'utf8');
  console.log(JSON.stringify(records, null, 2));
}

main().catch(error => { console.error(error); process.exitCode = 1; });
