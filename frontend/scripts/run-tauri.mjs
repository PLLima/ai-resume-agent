import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptsDir = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(scriptsDir, '..');
const repoRoot = path.resolve(frontendDir, '..');

const isWindows = process.platform === 'win32';
const tauriBin = path.join(
  frontendDir,
  'node_modules',
  '.bin',
  isWindows ? 'tauri.cmd' : 'tauri',
);

const env = { ...process.env };
const cargoBin = path.join(os.homedir(), '.cargo', 'bin');
if (fs.existsSync(cargoBin)) {
  const currentPath = env.PATH ?? '';
  const pathEntries = currentPath.split(path.delimiter);
  if (!pathEntries.includes(cargoBin)) {
    env.PATH = currentPath ? `${cargoBin}${path.delimiter}${currentPath}` : cargoBin;
  }
}

const args = process.argv.slice(2);
const child = spawn(tauriBin, args, {
  cwd: repoRoot,
  env,
  stdio: 'inherit',
  shell: isWindows,
});

child.on('exit', (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exit(code ?? 1);
});

child.on('error', (err) => {
  console.error(`Failed to launch Tauri CLI (${tauriBin}):`, err.message);
  process.exit(1);
});
