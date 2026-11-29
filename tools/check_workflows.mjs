// Machine-checks .github/workflows/*.yml and .github/dependabot.yml. Hosted execution is still unproven until
// GitHub runs them, but a file that does not parse, or that breaks a supply-chain rule, fails here first.
//   node tools/check_workflows.mjs
// Rules: valid YAML; explicit minimum `permissions`; every job has `timeout-minutes`; every third-party action is
// pinned to a full 40-character commit SHA; no `pull_request_target`; no untrusted `github.event.*` text
// interpolated into a `run:` script; checkout never persists credentials.
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import yaml from 'js-yaml';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const SHA = /^[0-9a-f]{40}$/;
const UNTRUSTED = /\$\{\{[^}]*github\.(event\.(issue|pull_request|comment|review|head_commit|commits)|head_ref)[^}]*\}\}/;

/** Parse YAML text with the strict core schema (no custom tags, no code). */
export function parseYaml(text) {
  return yaml.load(text, { schema: yaml.CORE_SCHEMA });
}

/** Return the list of problems found in one workflow document. */
export function checkWorkflow(name, doc) {
  const problems = [];
  const fail = (message) => problems.push(`${name}: ${message}`);
  if (typeof doc !== 'object' || doc === null || Array.isArray(doc)) return [`${name}: not a mapping`];
  const triggers = doc.on ?? doc.true; // YAML 1.1 reads a bare `on` key as the boolean true
  if (triggers === undefined) fail('no `on` triggers');
  const triggerNames = typeof triggers === 'string' ? [triggers] : Object.keys(triggers ?? {});
  if (triggerNames.includes('pull_request_target')) fail('pull_request_target is not allowed');
  if (doc.permissions === undefined) fail('top-level `permissions` is missing (state the minimum explicitly)');
  const jobs = doc.jobs ?? {};
  if (Object.keys(jobs).length === 0) fail('no jobs');
  for (const [jobName, job] of Object.entries(jobs)) {
    if (typeof job['timeout-minutes'] !== 'number') fail(`job ${jobName}: no timeout-minutes`);
    for (const [index, step] of (job.steps ?? []).entries()) {
      const where = `job ${jobName} step ${index + 1}`;
      if (step.uses) {
        const [action, ref = ''] = step.uses.split('@');
        if (!action.startsWith('./') && !SHA.test(ref)) fail(`${where}: ${step.uses} is not pinned to a full commit SHA`);
        if (action === 'actions/checkout' && step.with?.['persist-credentials'] !== false) {
          fail(`${where}: checkout must set persist-credentials: false`);
        }
      }
      if (typeof step.run === 'string' && UNTRUSTED.test(step.run)) {
        fail(`${where}: untrusted event text is interpolated into a script; pass it through env instead`);
      }
    }
  }
  return problems;
}

/** Return the problems found in dependabot.yml. */
export function checkDependabot(name, doc) {
  const problems = [];
  if (doc?.version !== 2 || !Array.isArray(doc.updates) || doc.updates.length === 0) {
    return [`${name}: expected {version: 2, updates: [...]}`];
  }
  for (const [index, update] of doc.updates.entries()) {
    for (const key of ['package-ecosystem', 'directory', 'schedule']) {
      if (update[key] === undefined) problems.push(`${name}: update ${index + 1} has no ${key}`);
    }
  }
  return problems;
}

function main() {
  const dir = join(root, '.github');
  const files = readdirSync(join(dir, 'workflows')).filter((f) => /\.ya?ml$/.test(f)).map((f) => join('workflows', f));
  files.push('dependabot.yml');
  const problems = [];
  for (const file of files) {
    let doc;
    try {
      doc = parseYaml(readFileSync(join(dir, file), 'utf8'));
    } catch (error) {
      problems.push(`${file}: does not parse: ${error.message.split('\n')[0]}`);
      continue;
    }
    problems.push(...(file === 'dependabot.yml' ? checkDependabot(file, doc) : checkWorkflow(file, doc)));
  }
  for (const problem of problems) console.error(problem);
  console.log(`${files.length} files checked: ${files.join(', ')}`);
  return problems.length === 0 ? 0 : 1;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) process.exit(main());
