import { applySkill } from '../skills-engine/apply.js';
import { initNanoclawDir } from '../skills-engine/init.js';

const args = process.argv.slice(2);
if (args.includes('--init')) {
  initNanoclawDir();
  console.log(JSON.stringify({ success: true, action: 'init' }));
} else if (!args[0]) {
  console.error('Usage: tsx scripts/apply-skill.ts [--init] <skill-dir>');
  process.exitCode = 1;
} else {
  const result = await applySkill(args[0]);
  console.log(JSON.stringify(result, null, 2));
  if (!result.success) process.exitCode = 1;
}
