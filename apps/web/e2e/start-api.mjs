// Starts the API for end-to-end tests on its own throwaway database: (re)seeds .e2e/e2e.db, then runs uvicorn on
// port 8100. Separate from the demo database, so test accounts and posts never appear in the demo city.
import { spawn, spawnSync } from 'node:child_process';
import { mkdirSync, rmSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const dir = path.join(root, '.e2e');
const py = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
rmSync(dir, { recursive: true, force: true });
mkdirSync(dir, { recursive: true });
const env = {
  ...process.env,
  PYTHONUTF8: '1',
  DATABASE_URL: `sqlite:///${path.join(dir, 'e2e.db').replaceAll('\\', '/')}`,
  UPLOAD_DIR: path.join(dir, 'uploads'),
  ENABLE_SCHEDULER: 'false',
};
const seed = spawnSync(py, [path.join(root, 'ml', 'seed_db.py'), '--n', '150'], { env, stdio: 'inherit' });
if (seed.status !== 0) process.exit(seed.status ?? 1);
const api = spawn(py, ['-m', 'uvicorn', 'app.main:app', '--app-dir', path.join(root, 'services', 'api'), '--host', '127.0.0.1', '--port', '8100'], {
  env,
  stdio: 'inherit',
});
const stop = () => api.kill();
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
process.on('exit', stop);
api.on('exit', (code) => process.exit(code ?? 0));
