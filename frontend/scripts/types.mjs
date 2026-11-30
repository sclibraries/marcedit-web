import { compileFromFile } from 'json-schema-to-typescript';
import { mkdtemp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

const schemaDirectory = path.resolve(process.cwd(), '../marcedit_web/schemas/api');
const generatedDirectory = path.resolve(process.cwd(), 'src/api/generated');
const mode = process.argv[2];

async function generate(directory) {
  const schemaFiles = (await readdir(schemaDirectory))
    .filter((file) => file.endsWith('.schema.json'))
    .sort();

  await mkdir(directory, { recursive: true });
  for (const file of schemaFiles) {
    const source = path.join(schemaDirectory, file);
    const output = path.join(directory, `${file.slice(0, -'.schema.json'.length)}.ts`);
    const declaration = await compileFromFile(source, { bannerComment: '' });
    await writeFile(output, declaration);
  }
}

async function listEntries(directory, relative = '') {
  const result = new Map();
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const name = path.join(relative, entry.name);
    if (entry.isDirectory()) {
      result.set(name, null);
      for (const [child, contents] of await listEntries(path.join(directory, entry.name), name)) {
        result.set(child, contents);
      }
    } else if (entry.isFile()) {
      result.set(name, await readFile(path.join(directory, entry.name)));
    } else {
      result.set(name, entry.isSymbolicLink() ? 'symbolic link' : 'special entry');
    }
  }
  return result;
}

async function check() {
  const temporaryRoot = await mkdtemp(path.join(os.tmpdir(), 'marcedit-api-types-'));
  const temporaryDirectory = path.join(temporaryRoot, 'generated');
  try {
    await generate(temporaryDirectory);
    const [expected, actual] = await Promise.all([
      listEntries(temporaryDirectory),
      listEntries(generatedDirectory),
    ]);
    const paths = [...new Set([...expected.keys(), ...actual.keys()])].sort();
    const differences = paths.filter((name) => {
      if (!expected.has(name) || !actual.has(name)) return true;
      const expectedContents = expected.get(name);
      const actualContents = actual.get(name);
      if (expectedContents === null || actualContents === null) {
        return expectedContents !== actualContents;
      }
      if (Buffer.isBuffer(expectedContents) && Buffer.isBuffer(actualContents)) {
        return !expectedContents.equals(actualContents);
      }
      return expectedContents !== actualContents;
    });

    if (differences.length > 0) {
      console.error(`Generated API types differ: ${differences.join(', ')}`);
      process.exitCode = 1;
    }
  } finally {
    await rm(temporaryRoot, { recursive: true, force: true });
  }
}

if (mode === 'generate') {
  await rm(generatedDirectory, { recursive: true, force: true });
  await mkdir(generatedDirectory, { recursive: true });
  await generate(generatedDirectory);
} else if (mode === 'check') {
  await check();
} else {
  throw new Error('Use "generate" or "check".');
}
