import { readdirSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { spawnSync } from 'node:child_process';

function collect(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? collect(path) : /\.test\.(?:ts|tsx|mjs)$/.test(entry.name) ? [path] : [];
  });
}

const files = process.argv.length > 2 ? process.argv.slice(2) : collect('src');
const result = spawnSync(process.execPath, ['--import', 'tsx', '--test', '--test-concurrency=4', ...files], {
  stdio: 'inherit', windowsHide: true,
  env: { ...process.env, TSX_TSCONFIG_PATH: resolve('tsconfig.test.json') },
});
if (result.error) console.error(result.error);
process.exitCode = result.status ?? 1;
