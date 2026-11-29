import { execFileSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

// Scenario [PKG-09] (docs/test-scenarios.md): the container's web stage builds the app from exactly the files the
// Dockerfile copies. The first real `docker build` (2026-11-23) failed because that stage type-checked a test which
// imports a file from tools/, a folder the stage does not copy. This test rebuilds the stage's file tree, without Docker,
// and type-checks it the way the Dockerfile does, so the same mistake fails here, on every run, and not on a first build.
const ROOT = resolve('.');
const DOCKERFILE = readFileSync(join(ROOT, 'Dockerfile'), 'utf8');
const TSC = join(ROOT, 'node_modules', 'typescript', 'bin', 'tsc');

/** The Dockerfile's `web` stage: its COPY sources and the tsc arguments of its build line. */
function webStage(): { copies: Array<{ from: string[]; to: string }>; tscArgs: string[] } {
  const stage = DOCKERFILE.split(/^FROM .* AS web$/m)[1]?.split(/^FROM /m)[0] ?? '';
  const copies = [...stage.matchAll(/^COPY ((?:\S+ )+)(\S+)$/gm)].map((m) => ({
    from: (m[1] ?? '').trim().split(/\s+/),
    to: m[2] ?? '',
  }));
  const build = /^RUN node node_modules\/typescript\/bin\/tsc (.*?) && /m.exec(stage)?.[1] ?? '';
  return { copies, tscArgs: build.split(/\s+/).filter(Boolean) };
}

/** Copy what the stage copies into a fresh folder (inside dist/, so module lookup still finds node_modules). */
function buildStageTree(parent: string): string {
  const tree = mkdtempSync(join(parent, 'web-stage-'));
  for (const { from, to } of webStage().copies) {
    for (const source of from) {
      const target = to.endsWith('/') || from.length > 1 ? join(tree, to, source) : join(tree, to);
      cpSync(join(ROOT, source), target, { recursive: true });
    }
  }
  return tree;
}

function typeCheck(tree: string, args: string[]): { ok: boolean; output: string } {
  try {
    execFileSync(process.execPath, [TSC, ...args], { cwd: tree, encoding: 'utf8', stdio: 'pipe' });
    return { ok: true, output: '' };
  } catch (error) {
    const failure = error as { stdout?: string; stderr?: string };
    return { ok: false, output: `${failure.stdout ?? ''}${failure.stderr ?? ''}` };
  }
}

describe('the container web stage', () => {
  const scratch = join(ROOT, 'dist');
  const createdDist = !existsSync(scratch);
  let tree = '';

  beforeAll(() => {
    mkdirSync(scratch, { recursive: true });
    tree = buildStageTree(scratch);
  });
  afterAll(() => {
    rmSync(tree, { recursive: true, force: true });
    if (createdDist && readdirSync(scratch).length === 0) rmSync(scratch, { recursive: true, force: true });
  });

  it('[PKG-09] finds the stage and what it copies (a check that finds nothing proves nothing)', () => {
    const { copies, tscArgs } = webStage();
    expect(copies.flatMap((c) => c.from)).toEqual(expect.arrayContaining(['package.json', 'src', 'public']));
    expect(tscArgs).toContain('--noEmit');
  });

  it('[PKG-09] type-checks, from only the files the Dockerfile copies, the code that ships', () => {
    const { tscArgs } = webStage();
    const result = typeCheck(tree, tscArgs);
    expect(result.output).toBe('');
    expect(result.ok).toBe(true);
  }, 120_000);

  it('[PKG-09] proves the check can fail: the whole project, tests included, cannot be checked from those files', () => {
    const result = typeCheck(tree, ['-p', 'tsconfig.json', '--noEmit']);
    expect(result.ok).toBe(false);
    expect(result.output).toMatch(/TS2307|TS18003/); // a test or fixture the stage does not have
  }, 120_000);
});
