// Runs every quality gate in order and stops at the first failure.
//   node tools/check.mjs            all offline gates except the browser tests
//   node tools/check.mjs --e2e      also run the Playwright tests in Microsoft Edge
//   node tools/check.mjs --audit    also check every pinned dependency against OSV (needs network; exit 2 from
//                                   that gate means "could not run", which is reported as a failure, never a pass)
//   node tools/check.mjs --package  also build the wheel, install it in a clean virtual environment outside the
//                                   repository and test it over HTTP (needs network for the hash-checked install)
// Commands are spawned with argument arrays (no shell), so nothing is interpolated into shell code.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const backend = join(root, 'backend');
const python = [join(root, '.venv', 'Scripts', 'python.exe'), join(root, '.venv', 'bin', 'python')].find(existsSync);
const bin = (path) => join(root, 'node_modules', path);
const node = (script, ...args) => [process.execPath, bin(script), ...args];

const gates = [
  ['TypeScript', node('typescript/bin/tsc', '--noEmit')],
  ['ESLint', node('eslint/bin/eslint.js', '.')],
  ['Vitest + coverage', node('vitest/vitest.mjs', 'run', '--coverage')],
  ['Production build', node('vite/bin/vite.js', 'build')],
  ['Ruff', [python, '-m', 'ruff', 'check', 'src', 'tests', '../tools'], backend],
  ['mypy (strict)', [python, '-m', 'mypy', 'src'], backend],
  ['pytest + coverage', [python, '-m', 'pytest', 'tests', '-q', '--cov', '--cov-branch'], backend],
  ['Catalog contract fixture', [python, 'tools/dump_catalog.py', '--check']],
  ['Secret scan', [python, 'tools/scan_secrets.py']],
  ['Workflow files', [process.execPath, 'tools/check_workflows.mjs']],
];
if (process.argv.includes('--package')) {
  gates.push(['Build wheel', [python, 'tools/build_package.py']]);
  gates.push(['Clean install + HTTP smoke test', [python, 'tools/verify_wheel.py']]);
}
if (process.argv.includes('--audit')) gates.push(['Dependency audit (OSV)', [python, 'tools/audit_deps.py']]);
if (process.argv.includes('--e2e')) gates.push(['Playwright (Edge)', node('@playwright/test/cli.js', 'test')]);

if (!python) {
  console.error('No .venv found; see README "Quick start".');
  process.exit(2);
}
for (const [name, [command, ...args], cwd = root] of gates) {
  console.log(`\n=== ${name}`);
  const started = Date.now();
  const result = spawnSync(command, args, { cwd, stdio: 'inherit' });
  const seconds = ((Date.now() - started) / 1000).toFixed(1);
  if (result.status !== 0) {
    console.error(`\n✗ ${name} failed (exit ${result.status ?? result.signal}) after ${seconds}s`);
    process.exit(1);
  }
  console.log(`✓ ${name} (${seconds}s)`);
}
console.log('\nAll gates passed.');
