import { execSync } from 'child_process';
import fs from 'fs';
import path from 'path';
import { parse, stringify } from 'yaml';

import type { SkillManifest } from './types.js';

type Dependencies = Record<string, string>;

export function areRangesCompatible(
  existing: string,
  requested: string,
): { compatible: boolean; resolved: string } {
  if (existing === requested) return { compatible: true, resolved: existing };
  const prefix = existing[0];
  const left = existing.slice(1).split('.');
  const right = requested.slice(1).split('.');
  if (
    (prefix !== '^' && prefix !== '~') ||
    prefix !== requested[0] ||
    left[0] !== right[0] ||
    (prefix === '~' && left[1] !== right[1])
  ) {
    return { compatible: false, resolved: existing };
  }
  for (let i = 0; i < Math.max(left.length, right.length); i++) {
    const a = parseInt(left[i] ?? '0', 10);
    const b = parseInt(right[i] ?? '0', 10);
    if (a !== b)
      return { compatible: true, resolved: a >= b ? existing : requested };
  }
  return { compatible: true, resolved: existing };
}

function sorted(deps: Dependencies) {
  return Object.fromEntries(
    Object.entries(deps).sort(([a], [b]) => a.localeCompare(b)),
  );
}

export function mergeNpmDependencies(
  file: string,
  additions: Dependencies,
): void {
  const pkg: { dependencies?: Dependencies; devDependencies?: Dependencies } =
    JSON.parse(fs.readFileSync(file, 'utf8'));
  const deps = pkg.dependencies ?? {};
  for (const [name, requested] of Object.entries(additions)) {
    const existing = deps[name] ?? pkg.devDependencies?.[name];
    const { compatible, resolved } = areRangesCompatible(
      existing ?? requested,
      requested,
    );
    if (!compatible)
      throw new Error(
        `Dependency conflict: ${name} is already at ${existing}, skill wants ${requested}`,
      );
    deps[name] = resolved;
  }
  pkg.dependencies = sorted(deps);
  if (pkg.devDependencies) pkg.devDependencies = sorted(pkg.devDependencies);
  fs.writeFileSync(file, JSON.stringify(pkg, null, 2) + '\n');
}

export function mergeEnvAdditions(file: string, additions: string[]): void {
  const content = fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : '';
  const existing = new Set(
    [...content.matchAll(/^([A-Za-z_]\w*)=/gm)].map((match) => match[1]),
  );
  const missing = [...new Set(additions)].filter((name) => !existing.has(name));
  if (!missing.length) return;
  const newline = content && !content.endsWith('\n') ? '\n' : '';
  fs.appendFileSync(
    file,
    `${newline}\n# Added by skill\n${missing.join('=\n')}=\n`,
  );
}

function hostPorts(service: unknown): string[] {
  const ports = (service as { ports?: unknown })?.ports;
  if (!Array.isArray(ports)) return [];
  return ports
    .map(String)
    .filter((port) => port.includes(':'))
    .map((port) => port.split(':')[0])
    .filter(Boolean);
}

export function mergeDockerComposeServices(
  file: string,
  additions: Record<string, unknown>,
): void {
  const compose = fs.existsSync(file)
    ? (parse(fs.readFileSync(file, 'utf8')) ?? {})
    : { version: '3' };
  const services = (compose.services ??= {});
  const used = new Set(Object.values(services).flatMap(hostPorts));
  for (const [name, service] of Object.entries(additions)) {
    if (services[name]) continue;
    for (const port of hostPorts(service)) {
      if (used.has(port))
        throw new Error(
          `Port collision: host port ${port} from service "${name}" is already in use`,
        );
      used.add(port);
    }
    services[name] = service;
  }
  fs.writeFileSync(file, stringify(compose));
}

export function runNpmInstall(cwd = process.cwd()): void {
  execSync('npm install', { stdio: 'inherit', cwd });
}

export const structuredFiles = [
  'package.json',
  'package-lock.json',
  '.env.example',
  'docker-compose.yml',
];

export function applyStructured(
  manifests: SkillManifest[],
  root: string,
  replay: boolean,
): void {
  const changes = manifests.flatMap((manifest) => manifest.structured ?? []);
  const dependencies = changes.flatMap((change) =>
    change.npm_dependencies ? [change.npm_dependencies] : [],
  );
  const env = changes.flatMap((change) => change.env_additions ?? []);
  const services = Object.assign(
    {},
    ...changes.map((change) => change.docker_compose_services),
  );
  const deps = Object.assign({}, ...dependencies);

  if (dependencies.length)
    mergeNpmDependencies(path.join(root, 'package.json'), deps);
  if (env.length) mergeEnvAdditions(path.join(root, '.env.example'), env);
  if (
    Object.keys(services).length ||
    (!replay && changes[0]?.docker_compose_services)
  ) {
    mergeDockerComposeServices(path.join(root, 'docker-compose.yml'), services);
  }
  if (!dependencies.length || (!replay && !Object.keys(deps).length)) return;
  try {
    runNpmInstall(root);
  } catch (error) {
    if (!replay) throw error;
  }
}
