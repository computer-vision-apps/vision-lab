/** Types for tools/check_workflows.mjs, so the unit test that exercises it is type-checked. */
export function parseYaml(text: string): unknown;
export function checkWorkflow(name: string, doc: unknown): string[];
export function checkDependabot(name: string, doc: unknown): string[];
