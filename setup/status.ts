// The setup skill reads one complete block at a time from stdout.
type Fields = Record<string, string | number | boolean>;

export function emitStatus(step: string, fields: Fields): void {
  const body = Object.entries(fields).map(([key, value]) => `${key}: ${value}`);
  console.log(
    [`=== NANOCLAW SETUP: ${step} ===`, ...body, '=== END ==='].join('\n'),
  );
}

export function finish(step: string, fields: Fields, exitCode = 0): void {
  emitStatus(step, {
    ...fields,
    STATUS: exitCode ? 'failed' : 'success',
    LOG: 'logs/setup.log',
  });
  if (exitCode) process.exitCode = exitCode;
}
