# Checks: final run of 2026-11-29

Machine: Windows 11 Home, AMD Ryzen 7 7840HS, 31 GB RAM. Python 3.13.15, Node 22.13.1, Microsoft Edge. Branch
`v2/real-product`.

## All gates

Command: `node tools/check.mjs --e2e --audit --package`. Result: all gates passed.

| Gate | Result |
|---|---|
| TypeScript, ESLint | passed |
| Vitest with coverage | 197 tests passed; statements 99.08%, branches 92.62%, functions 98.69%, lines 99.51% |
| Production build | passed |
| Ruff, mypy (strict) | passed |
| pytest with coverage | 621 passed, 1 skipped (a symbolic-link test this Windows account cannot run); 98% combined |
| Catalog contract fixture | passed |
| Secret scan | 300 files, 9 rules, 0 findings |
| Workflow files | passed |
| Wheel build, clean install and HTTP smoke test | passed |
| Dependency audit (OSV) | 44 PyPI and 511 npm packages, 0 findings, positive control detected |
| Playwright in Edge | 17 passed |

Each milestone commit was also checked on its own, in a clean worktree without the downloaded models, with
`node tools/check.mjs`: all gates passed every time, and the real-model test was skipped with its reason.

## README quick start

The README's commands, run in order from a fresh clone of the branch in PowerShell: setup took 49 seconds with warm
package caches, the server became ready, the page and its 20 samples were served, and the command-line example wrote
`lines.png`.

## Exercises

`python -m pytest exercises -m exercise`: 29 tests fail against the stubs (each raises `NotImplementedError`), pass
against reference solutions kept outside the repository, and are skipped without `-m exercise`.

## Links and text

Every relative link and heading anchor in the Markdown files resolves; 16 of 17 external links answered 200 and the
seventeenth failed only in the checker's URL parsing (its parentheses are now percent-encoded). The search for the
terms the documentation standard excludes leaves only code, folder names and architecture decision numbers.

Container and demo: [container-and-demo.md](container-and-demo.md). Lessons: [lessons.md](lessons.md).
