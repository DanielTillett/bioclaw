import { logger } from '../src/logger.js';
import { emitStatus } from './status.js';

const steps = [
  'environment',
  'channels',
  'container',
  'whatsapp-auth',
  'groups',
  'register',
  'mounts',
  'service',
  'verify',
];

async function main(args: string[]): Promise<void> {
  const index = args.indexOf('--step');
  const step = index < 0 ? undefined : args.splice(index, 2)[1];
  if (!step || !steps.includes(step)) {
    if (step) {
      console.error(`Unknown step: ${step}`);
      console.error(`Available steps: ${steps.join(', ')}`);
    } else {
      console.error(
        `Usage: npx tsx setup/index.ts --step <${steps.join('|')}> [args...]`,
      );
    }
    process.exitCode = 1;
    return;
  }

  try {
    const { run } = await import(`./${step}.js`);
    await run(args.filter((arg) => arg !== '--'));
  } catch (err) {
    logger.error({ step, err }, 'Setup step failed');
    emitStatus(step.toUpperCase(), {
      STATUS: 'failed',
      ERROR: err instanceof Error ? err.message : String(err),
    });
    process.exitCode = 1;
  }
}

await main(process.argv.slice(2));
