// Runs a command while every CPU core is kept busy, to expose timing-sensitive tests before CI does.
//   node tools/under-load.mjs -- node tools/check.mjs --e2e
//   node tools/under-load.mjs --burners=32 -- node node_modules/vitest/vitest.mjs run
// Burners are worker threads in this process, so they stop when the command exits or this process is killed.
// The command is spawned with an argument array (no shell), so nothing is interpolated into shell code.
import { spawn } from 'node:child_process';
import { availableParallelism } from 'node:os';
import { Worker } from 'node:worker_threads';

const args = process.argv.slice(2);
const separator = args.indexOf('--');
const options = separator === -1 ? [] : args.slice(0, separator);
const command = separator === -1 ? [] : args.slice(separator + 1);
const burnersFlag = options.find((option) => option.startsWith('--burners='));
const burners = burnersFlag ? Number(burnersFlag.slice('--burners='.length)) : availableParallelism();

if (command.length === 0 || !Number.isInteger(burners) || burners < 1 || burners > 256) {
  console.error('usage: node tools/under-load.mjs [--burners=N (1-256)] -- <command> [args...]');
  process.exit(2);
}

const BUSY_LOOP = 'let x = 0; for (;;) { x = (x * 1103515245 + 12345) % 2147483648; }';
const workers = Array.from({ length: burners }, () => new Worker(BUSY_LOOP, { eval: true }));
console.log(`[under-load] ${burners} busy threads on ${availableParallelism()} logical cores; running: ${command.join(' ')}`);

const started = Date.now();
const child = spawn(command[0], command.slice(1), { stdio: 'inherit' });
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => child.kill(signal));
}
const finish = async (status) => {
  await Promise.all(workers.map((worker) => worker.terminate()));
  console.log(`[under-load] exit ${status} after ${((Date.now() - started) / 1000).toFixed(1)}s`);
  process.exit(status);
};
child.on('error', (error) => {
  console.error(`[under-load] could not start the command: ${error.message}`);
  void finish(2);
});
child.on('exit', (code, signal) => void finish(code ?? (signal ? 1 : 0)));
