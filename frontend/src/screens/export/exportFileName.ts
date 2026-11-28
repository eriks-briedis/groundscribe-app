const MAX_LENGTH = 80;

/** Names Windows keeps for devices: a file called this cannot be created there, whatever its extension. */
const RESERVED = /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])$/;

/**
 * The name of the exported file: the project's title, lower case, with each
 * run of anything but letters, digits and the marks that belong to letters
 * (`ö` in its decomposed form, the vowel signs of many scripts) as one hyphen.
 * Letters of every script are kept; what is left is safe on any file system,
 * a name that Windows reserves for a device included, which gets `-article`.
 */
export function exportFileName(title: string): string {
  const stem = title
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, '-')
    .replace(/^-+|-+$/g, '');
  // Counted in characters, not UTF-16 units, so that the cut never splits one.
  const limited = Array.from(stem).slice(0, MAX_LENGTH).join('').replace(/-+$/, '');
  const name = limited || 'article';
  return `${RESERVED.test(name) ? `${name}-article` : name}.md`;
}
