import { describe, expect, it } from 'vitest';
import { checkDependabot, checkWorkflow, parseYaml } from '../../tools/check_workflows.mjs';

const SHA = '11d5960a326750d5838078e36cf38b85af677262';
const check = (text: string): string[] => checkWorkflow('w.yml', parseYaml(text));

const GOOD = `
on: { push: { branches: [main] } }
permissions: { contents: read }
jobs:
  build:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@${SHA}
        with: { persist-credentials: false }
      - run: echo "$TITLE"
        env: { TITLE: "\${{ github.event.pull_request.title }}" }
`;

describe('workflow checker', () => {
  it('[PKG-11] accepts a minimal, pinned, least-privilege workflow (negative control)', () => {
    expect(check(GOOD)).toEqual([]);
  });

  it.each([
    ['a movable tag', GOOD.replace(SHA, 'v4'), 'is not pinned to a full commit SHA'],
    ['a short SHA', GOOD.replace(SHA, '11d5960'), 'is not pinned to a full commit SHA'],
    ['missing permissions', GOOD.replace('permissions: { contents: read }\n', ''), 'permissions'],
    ['a job without a timeout', GOOD.replace('    timeout-minutes: 5\n', ''), 'no timeout-minutes'],
    ['persisted credentials', GOOD.replace('persist-credentials: false', 'persist-credentials: true'), 'persist-credentials'],
    ['pull_request_target', GOOD.replace('on: { push', 'on: { pull_request_target: {}, push'), 'pull_request_target'],
    ['untrusted text in a script', GOOD.replace('echo "$TITLE"', 'echo "${{ github.event.pull_request.title }}"'), 'untrusted event text'],
    ['a branch name in a script', GOOD.replace('echo "$TITLE"', 'echo ${{ github.head_ref }}'), 'untrusted event text'],
    ['no jobs', 'on: push\npermissions: {}\njobs: {}\n', 'no jobs'],
  ])('rejects %s (positive control)', (_label, text, expected) => {
    expect(check(text).join('\n')).toContain(expected);
  });

  it('reads the bare `on` key that YAML 1.1 turns into a boolean', () => {
    expect(check(GOOD.replace('on:', 'true:'))).toEqual([]);
    expect(check(GOOD.replace(/on: \{.*\}\n/, ''))).toEqual(['w.yml: no `on` triggers']);
  });

  it('[PKG-11] rejects documents that are not mappings', () => {
    expect(checkWorkflow('w.yml', null)).toEqual(['w.yml: not a mapping']);
    expect(checkWorkflow('w.yml', [1])).toEqual(['w.yml: not a mapping']);
  });

  it('[PKG-11] checks the dependabot file shape', () => {
    const ok = { version: 2, updates: [{ 'package-ecosystem': 'npm', directory: '/', schedule: { interval: 'weekly' } }] };
    expect(checkDependabot('d.yml', ok)).toEqual([]);
    expect(checkDependabot('d.yml', { version: 1 })).toHaveLength(1);
    expect(checkDependabot('d.yml', { version: 2, updates: [{ directory: '/' }] })).toHaveLength(2);
  });
});
