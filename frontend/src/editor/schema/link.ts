import { Mark, mergeAttributes } from '@tiptap/core';

/** Links may only lead to the web or to a mail client, and carry no whitespace or control characters. */
export function isAllowedHref(href: string): boolean {
  return /^(?:https?:\/\/|mailto:)/i.test(href) && !/[\s\u0000-\u001f\u007f]/.test(href);
}

/** What the author meant by what they typed: a bare domain becomes an https link. */
export function normaliseHref(input: string): string | null {
  const trimmed = input.trim();
  if (trimmed === '') return null;
  if (isAllowedHref(trimmed)) return trimmed;
  if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed)) return null;
  const candidate = trimmed.includes('@') && !trimmed.includes('/') ? `mailto:${trimmed}` : `https://${trimmed}`;
  return isAllowedHref(candidate) ? candidate : null;
}

export const Link = Mark.create({
  name: 'link',
  // Typing after a link continues in plain text.
  inclusive: false,

  addAttributes() {
    return {
      href: {
        default: null,
        parseHTML: (element) => element.getAttribute('href'),
      },
    };
  },

  parseHTML() {
    return [
      {
        tag: 'a[href]',
        getAttrs: (element) => (isAllowedHref(element.getAttribute('href') ?? '') ? null : false),
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    return ['a', mergeAttributes(HTMLAttributes, { rel: 'noopener noreferrer nofollow' }), 0];
  },
});
