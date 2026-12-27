import fs from 'fs';
import path from 'path';

import { projectPath } from './fs-utils.js';
import type { FileOperation, FileOpsResult } from './types.js';

export function executeFileOps(
  ops: FileOperation[],
  projectRoot: string,
): FileOpsResult {
  const executed: FileOperation[] = [];
  const warnings: string[] = [];
  const fail = (error: string): FileOpsResult => ({
    success: false,
    executed,
    warnings,
    errors: [error],
  });
  function resolve(name: string) {
    try {
      return path.resolve(projectRoot, projectPath(name, projectRoot, false));
    } catch {
      return null;
    }
  }

  for (const op of ops) {
    const { type, from, to } = op;
    if (type === 'delete') {
      if (!op.path) return fail("delete: requires 'path'");
      const file = resolve(op.path);
      if (!file) return fail(`delete: path escapes project root: ${op.path}`);
      if (fs.existsSync(file)) fs.unlinkSync(file);
      else warnings.push(`delete: file does not exist (skipped): ${op.path}`);
    } else if (type === 'move' || type === 'rename') {
      if (!from || !to) return fail(`${type}: requires 'from' and 'to'`);
      const source = resolve(from);
      const target = resolve(to);
      if (!source || !target)
        return fail(
          `${type}: path escapes project root: ${source ? to : from}`,
        );
      if (!fs.existsSync(source))
        return fail(`${type}: source does not exist: ${from}`);
      if (fs.lstatSync(target, { throwIfNoEntry: false }))
        return fail(`${type}: target already exists: ${to}`);
      if (type === 'move')
        fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.renameSync(source, target);
    } else {
      return fail(`unknown operation type: ${type}`);
    }
    executed.push(op);
  }
  return { success: true, executed, warnings, errors: [] };
}
