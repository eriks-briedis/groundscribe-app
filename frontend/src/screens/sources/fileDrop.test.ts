import { describe, expect, it } from 'vitest';

import { carriesFiles, filesFromDrop } from './fileDrop';

const file = (name: string) => new File(['text'], name);

function fileEntry(name: string): FileSystemEntry {
  return { isFile: true, isDirectory: false, name, file: (done: (file: File) => void) => done(file(name)) } as unknown as FileSystemEntry;
}

/** A folder that hands over its children in batches, as browsers do, then an empty one. */
function folderEntry(name: string, ...batches: FileSystemEntry[][]): FileSystemEntry {
  return {
    isFile: false,
    isDirectory: true,
    name,
    createReader: () => {
      const remaining = [...batches];
      return { readEntries: (done: (entries: FileSystemEntry[]) => void) => done(remaining.shift() ?? []) };
    },
  } as unknown as FileSystemEntry;
}

const item = (entry: FileSystemEntry | null) => ({ kind: 'file', webkitGetAsEntry: () => entry });

const transferOf = (files: File[], items?: unknown[]) => ({ types: ['Files'], files, items }) as unknown as DataTransfer;

describe('what a drag carries', () => {
  it('recognises a drag of files', () => {
    expect(carriesFiles({ types: ['Files'] } as unknown as DataTransfer)).toBe(true);
  });

  it('does not take a drag of text or a link for files', () => {
    expect(carriesFiles({ types: ['text/plain', 'text/html'] } as unknown as DataTransfer)).toBe(false);
    expect(carriesFiles(null)).toBe(false);
  });
});

describe('the files of a drop', () => {
  it('returns every file that was dropped', async () => {
    const files = [file('eval-run-notes.md'), file('retrieval-results.csv')];

    await expect(filesFromDrop(transferOf(files))).resolves.toEqual(files);
  });

  it('returns the plain files when the browser cannot name the entries', async () => {
    const files = [file('eval-run-notes.md')];

    await expect(filesFromDrop(transferOf(files, [{ kind: 'file' }]))).resolves.toEqual(files);
  });

  it('returns the files inside a dropped folder, however many batches it hands them over in', async () => {
    const folder = folderEntry('notes', [fileEntry('a.md'), folderEntry('more', [fileEntry('b.md')])], [fileEntry('c.md')]);

    const files = await filesFromDrop(transferOf([file('notes')], [item(folder), item(fileEntry('d.md'))]));

    expect(files.map((entry) => entry.name)).toEqual(['a.md', 'b.md', 'c.md', 'd.md']);
  });

  it('leaves out the files a system hides in a folder', async () => {
    const folder = folderEntry('notes', [fileEntry('.DS_Store'), fileEntry('a.md')]);

    const files = await filesFromDrop(transferOf([file('notes')], [item(folder)]));

    expect(files.map((entry) => entry.name)).toEqual(['a.md']);
  });

  it('falls back to the plain files when a folder cannot be read', async () => {
    const broken = {
      isFile: false,
      isDirectory: true,
      name: 'notes',
      createReader: () => ({ readEntries: (_done: unknown, fail: (problem: Error) => void) => fail(new Error('denied')) }),
    } as unknown as FileSystemEntry;
    const plain = [file('notes')];

    await expect(filesFromDrop(transferOf(plain, [item(broken)]))).resolves.toEqual(plain);
  });
});
