import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// docs/test-scenarios.md lists the user scenarios; each test names the scenario it proves ("[RES-03]" in a test title,
// "# Scenario [RES-14]" above a pytest test). This keeps the two in step: a scenario without a test, or a test citing a
// scenario nobody wrote down, fails here. Program standard: portfolio_cv_backend_plan/05_QA_SCENARIO_TESTING_STANDARD.md.
const CATALOGUE = 'docs/test-scenarios.md';
const ROW = /^\| ([A-Z0-9]+-\d{2}) \|.*\| (P[123]) \| (.+) \|$/;
const TAG = /\[([A-Z0-9]+-\d{2})\]/g;
const TEST_FILE = /(\.test\.tsx?|\.spec\.ts|[\\/]test_[a-z0-9_]+\.py)$/;
// OPS-05, PKG-01 and PKG-10 run real processes (the last needs a Docker engine, so it is not part of `npm run check`)
const TOOLS_THAT_ARE_PROOFS = ['tools/load_test.py', 'tools/verify_wheel.py', 'tools/verify_container.sh'];

interface Scenario {
  readonly id: string;
  readonly manualOnly: boolean;
}

function catalogue(): Scenario[] {
  return readFileSync(CATALOGUE, 'utf8')
    .split(/\r?\n/)
    .map((line) => ROW.exec(line))
    .filter((match): match is RegExpExecArray => match !== null)
    .map((match) => ({ id: match[1] ?? '', manualOnly: (match[3] ?? '').trim() === '**manual**' }));
}

function proofFiles(): string[] {
  const tests = ['src', 'tests', 'backend/tests'].flatMap((root) =>
    readdirSync(root, { recursive: true, encoding: 'utf8' })
      .map((name) => join(root, name))
      .filter((path) => TEST_FILE.test(path) && !path.endsWith(join('unit', 'scenarios.test.ts'))),
  );
  return [...tests, ...TOOLS_THAT_ARE_PROOFS];
}

function tagsByFile(): Map<string, Set<string>> {
  const found = new Map<string, Set<string>>();
  for (const file of proofFiles()) {
    for (const match of readFileSync(file, 'utf8').matchAll(TAG)) {
      const id = match[1] ?? '';
      found.set(id, (found.get(id) ?? new Set<string>()).add(file));
    }
  }
  return found;
}

const untested = (scenarios: readonly Scenario[], tags: Map<string, Set<string>>): string[] =>
  scenarios.filter((s) => !s.manualOnly && !tags.has(s.id)).map((s) => s.id);

describe('the scenario catalogue and the tests agree', () => {
  const scenarios = catalogue();
  const tags = tagsByFile();

  it('reads the catalogue (a check that finds nothing proves nothing)', () => {
    expect(scenarios.length).toBeGreaterThanOrEqual(140);
    expect(new Set(scenarios.map((s) => s.id)).size).toBe(scenarios.length); // no ID written twice
    expect(tags.size).toBeGreaterThanOrEqual(130);
  });

  it('has at least one test for every scenario that is not marked manual', () => {
    expect(untested(scenarios, tags)).toEqual([]);
  });

  it('has no test that cites a scenario missing from the catalogue', () => {
    const known = new Set(scenarios.map((s) => s.id));
    expect([...tags.keys()].filter((id) => !known.has(id))).toEqual([]);
  });

  it('proves the checker can fail: an untested scenario would be reported', () => {
    expect(untested([...scenarios, { id: 'ZZZ-99', manualOnly: false }], tags)).toEqual(['ZZZ-99']);
  });
});
