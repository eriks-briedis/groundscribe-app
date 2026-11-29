/** What a drag carries, and the files in a drop. Kept out of the components so each can be tested alone. */

/** Whether a drag brings files; dragging text or a link does not, so the editor's own drags are left alone. */
export function carriesFiles(transfer: DataTransfer | null): boolean {
  return transfer !== null && Array.from(transfer.types ?? []).includes('Files');
}

const fileOf = (entry: FileSystemFileEntry) => new Promise<File>((resolve, reject) => entry.file(resolve, reject));

const childrenOf = (reader: FileSystemDirectoryReader) =>
  new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));

async function filesIn(entry: FileSystemEntry): Promise<File[]> {
  if (entry.isFile) return [await fileOf(entry as FileSystemFileEntry)];
  const reader = (entry as FileSystemDirectoryEntry).createReader();
  const files: File[] = [];
  // A reader hands over its entries in batches and says it is done with an empty one.
  for (let batch = await childrenOf(reader); batch.length > 0; batch = await childrenOf(reader)) {
    for (const child of batch) {
      // Files a system hides in a folder (`.DS_Store`) were not chosen by the person.
      if (!child.name.startsWith('.')) files.push(...(await filesIn(child)));
    }
  }
  return files;
}

/**
 * The files of a drop, with those inside dropped folders when the browser lets
 * them be read; otherwise the plain files.
 *
 * Everything the drop holds is taken before the first `await`: the browser empties it when the event ends.
 */
export async function filesFromDrop(transfer: DataTransfer): Promise<File[]> {
  const plain = Array.from(transfer.files);
  const entries = Array.from(transfer.items ?? [])
    .filter((item) => item.kind === 'file')
    .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null));
  if (entries.length === 0 || entries.some((entry) => entry === null)) return plain;
  try {
    return (await Promise.all(entries.map((entry) => filesIn(entry as FileSystemEntry)))).flat();
  } catch {
    return plain;
  }
}
