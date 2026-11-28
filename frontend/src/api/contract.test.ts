// @vitest-environment node
/**
 * The generated API types are a build product kept under version control, so
 * they can drift from the contract they were built from. This regenerates them
 * and compares.
 */
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { expect, it } from 'vitest';

const CONTRACTS = resolve(process.cwd(), '..', 'contracts');
const GENERATOR = resolve(process.cwd(), 'node_modules', '.bin', 'openapi-typescript');

it('contracts/api-types.ts is what `npm run contract` generates from openapi.json', () => {
  const directory = mkdtempSync(join(tmpdir(), 'groundscribe-contract-'));
  try {
    const fresh = join(directory, 'api-types.ts');
    execFileSync(GENERATOR, [join(CONTRACTS, 'openapi.json'), '--output', fresh], { stdio: 'pipe' });

    expect(readFileSync(join(CONTRACTS, 'api-types.ts'), 'utf-8')).toBe(readFileSync(fresh, 'utf-8'));
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
}, 30_000);
