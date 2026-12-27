import fs from 'fs';
import path from 'path';

// Resolve existing ancestors too, including a symlink above a missing directory.
// Rename and unlink operate on the leaf itself, so only check its parent there.
export function projectPath(
  name: string,
  root = process.cwd(),
  followLeaf = true,
): string {
  if (typeof name !== 'string' || !name.trim())
    throw new Error(`Invalid remap path: "${name}"`);
  root = path.resolve(root);
  const target = path.resolve(root, name);
  if (target === root)
    throw new Error(`Path remap points to project root: "${name}"`);
  if (!target.startsWith(root + path.sep))
    throw new Error(`Path remap escapes project root: "${name}"`);

  let anchor = followLeaf ? target : path.dirname(target);
  while (!fs.lstatSync(anchor, { throwIfNoEntry: false })) {
    const parent = path.dirname(anchor);
    if (parent === anchor) throw new Error(`Invalid remap path: "${name}"`);
    anchor = parent;
  }
  const realRoot = fs.realpathSync(root);
  const real = path.resolve(
    fs.realpathSync(anchor),
    path.relative(anchor, target),
  );
  if (!real.startsWith(realRoot + path.sep)) {
    throw new Error(`Path remap escapes project root via symlink: "${name}"`);
  }
  return followLeaf
    ? path.relative(realRoot, real)
    : path.relative(root, target);
}

export function copyFile(source: string, destination: string): void {
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  fs.copyFileSync(source, destination);
}

export function syncFile(source: string, destination: string): void {
  if (fs.existsSync(source)) copyFile(source, destination);
  else fs.rmSync(destination, { force: true });
}

export function filesUnder(dir: string): string[] {
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((entry) => !entry.isDirectory())
    .map((entry) =>
      path.relative(dir, path.join(entry.parentPath, entry.name)),
    );
}

export function copyDir(
  src: string,
  dest: string,
  excluded = new Set<string>(),
): void {
  const root = fs.lstatSync(src).isDirectory() ? src : path.dirname(src);
  fs.cpSync(src, dest, {
    recursive: true,
    dereference: true,
    filter(file) {
      if (excluded.has(path.basename(file))) return false;
      // A linked directory can lead outside the snapshot or back to its root.
      if (fs.lstatSync(file).isSymbolicLink()) {
        if (fs.statSync(file).isDirectory()) return false;
        projectPath(path.resolve(file), root);
      }
      return true;
    },
  });
}

export function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
