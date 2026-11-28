import { Mark, mergeAttributes } from '@tiptap/core';
import { Plugin, PluginKey } from '@tiptap/pm/state';

const ALLOWED_SCHEME = /^(?:https?:\/\/|mailto:)/i;
// The server refuses the same set: what `\s` matches, the C0 controls with DEL, and the C1 controls.
const FORBIDDEN_CHARACTER = /[\s\u0000-\u001f\u007f-\u009f]/;

/** The one rule for a link address, the server's too: http, https or mailto, and no whitespace or control characters. */
export function isAllowedHref(href: unknown): boolean {
  return typeof href === 'string' && ALLOWED_SCHEME.test(href) && !FORBIDDEN_CHARACTER.test(href);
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

/** Opens a link from the article in a new tab that cannot reach back into this one. */
function openLink(href: string): void {
  window.open(href, '_blank', 'noopener,noreferrer');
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
        getAttrs: (element) => (isAllowedHref(element.getAttribute('href')) ? null : false),
      },
    ];
  },

  renderHTML({ HTMLAttributes }) {
    return ['a', mergeAttributes(HTMLAttributes, { rel: 'noopener noreferrer nofollow' }), 0];
  },

  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: new PluginKey('openLink'),
        props: {
          // A plain click in the text places the caret, so following a link takes Ctrl or Cmd.
          // A DOM listener, so it also works when the editor is read-only.
          handleDOMEvents: {
            click(_view, event) {
              if (!event.ctrlKey && !event.metaKey) return false;
              const href = event.target instanceof Element ? event.target.closest('a[href]')?.getAttribute('href') : null;
              if (!href || !isAllowedHref(href)) return false;
              // Handled here, so the browser does not also open it.
              event.preventDefault();
              openLink(href);
              return true;
            },
          },
        },
      }),
    ];
  },
});
