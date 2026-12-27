#!/usr/bin/env node
// Render the Graphviz blocks in a skill as individual SVGs or one diagram.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

function diagrams(markdown) {
  return Array.from(
    markdown.matchAll(/\x60{3}dot[ \t]*\r?\n([\s\S]*?)\x60{3}/g),
    ([, source], index) => ({
      name: source.match(/\bdigraph\s+(\w+)/)?.[1] ?? 'graph_' + (index + 1),
      source: source.trim(),
    }),
  );
}

function combine(name, graphs) {
  const sections = graphs.map(({ name, source }, i) => {
    const body = source
      .slice(source.indexOf('{') + 1, source.lastIndexOf('}'))
      .replace(/^\s*rankdir\s*=\s*\w+\s*;?\s*$/gm, '')
      .trim();
    return [
      '  subgraph cluster_' + i + ' {',
      '    label="' + name + '";',
      body,
      '  }',
    ].join('\n');
  });
  const source = [
    'digraph "' + name + '" {',
    '  rankdir=TB;',
    '  compound=true;',
    '  newrank=true;',
    ...sections,
    '}',
  ].join('\n');
  return { name, source };
}

function main(args) {
  const dir = args.find((arg) => !arg.startsWith('--'));
  if (!dir)
    throw new Error('Usage: render-graphs.js <skill-directory> [--combine]');
  const file = path.resolve(dir, 'SKILL.md');
  const graphs = diagrams(fs.readFileSync(file, 'utf8'));
  if (!graphs.length) return console.log('No dot blocks found in', file);

  const output = path.resolve(dir, 'diagrams');
  fs.mkdirSync(output, { recursive: true });
  const together = args.includes('--combine');
  const name =
    path.basename(path.resolve(dir)).replace(/\W/g, '_') + '_combined';
  for (const graph of together ? [combine(name, graphs)] : graphs) {
    const base = path.join(output, graph.name);
    const svg = execFileSync('dot', ['-Tsvg'], {
      input: graph.source,
      maxBuffer: 10 * 1024 * 1024,
    });
    fs.writeFileSync(base + '.svg', svg);
    if (together) fs.writeFileSync(base + '.dot', graph.source);
    console.log('Rendered', base + '.svg');
  }
}

try {
  main(process.argv.slice(2));
} catch (error) {
  console.error(
    error.code === 'ENOENT' && error.path === 'dot'
      ? 'Install Graphviz to render diagrams.'
      : error.message,
  );
  process.exitCode = 1;
}
