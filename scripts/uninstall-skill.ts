#!/usr/bin/env npx tsx
import { uninstallSkill } from '../skills-engine/uninstall.js';

const name = process.argv[2];
if (!name) {
  console.error('Usage: npx tsx scripts/uninstall-skill.ts <skill-name>');
  process.exitCode = 1;
} else {
  console.log(`Uninstalling skill: ${name}`);
  try {
    const result = await uninstallSkill(name);
    if (result.customPatchWarning) {
      console.warn(`\nWarning: ${result.customPatchWarning}`);
      console.warn(
        'To proceed, remove the custom_patch from state.yaml and re-run.',
      );
    } else if (!result.success) {
      console.error(`\nFailed: ${result.error}`);
    } else {
      console.log(`\nSuccessfully uninstalled: ${name}`);
      if (result.replayResults) {
        console.log('Replay test results:');
        for (const [skill, passed] of Object.entries(result.replayResults)) {
          console.log(`  ${skill}: ${passed ? 'PASS' : 'FAIL'}`);
        }
      }
    }
    if (!result.success) process.exitCode = 1;
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  }
}
