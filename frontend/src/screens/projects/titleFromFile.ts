/**
 * The title a project starts with when it is begun by dropping files: the first
 * file's name without its extension, dashes and underscores as spaces, and the
 * first letter capitalised. Empty when the name leaves nothing to call it.
 */
export function titleFromFile(fileName: string): string {
  const dot = fileName.lastIndexOf('.');
  const stem = dot > 0 ? fileName.slice(0, dot) : fileName;
  const words = stem.replace(/[-_]+/g, ' ').replace(/\s+/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
