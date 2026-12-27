#!/usr/bin/env npx tsx
import { rebase } from '../skills-engine/rebase.js';

const result = await rebase(process.argv[2]);
console.log(JSON.stringify(result, null, 2));
if (!result.success) process.exitCode = 1;
