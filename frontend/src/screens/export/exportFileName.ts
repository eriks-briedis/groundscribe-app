const MAX_LENGTH = 80;

/**
 * The name of the exported file: the project's title, lower case, with each
 * run of anything but letters, digits and the marks that belong to letters
 * (`ö` in its decomposed form, the vowel signs of many scripts) as one hyphen.
 * Letters of every script are kept; what is left is safe on any file system.
 */
export function exportFileName(title: string): string {
  const stem = title
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, '-')
    .replace(/^-+|-+$/g, '');
  // Counted in characters, not UTF-16 units, so that the cut never splits one.
  const limited = Array.from(stem).slice(0, MAX_LENGTH).join('').replace(/-+$/, '');
  return `${limited || 'article'}.md`;
}
