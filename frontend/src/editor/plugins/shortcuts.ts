import { Extension } from '@tiptap/core';

export interface ShortcutOptions {
  onRequestLink: () => void;
  /** Without it the shortcut is not bound, so the key keeps its other meaning. */
  onRequestComment?: () => void;
}

/** Shortcuts whose action lives in the interface around the editor rather than in the document. */
export const Shortcuts = Extension.create<ShortcutOptions>({
  name: 'shortcuts',

  addKeyboardShortcuts() {
    const { onRequestLink, onRequestComment } = this.options;
    return {
      'Mod-k': () => {
        onRequestLink();
        return true;
      },
      ...(onRequestComment && {
        'Mod-Alt-m': () => {
          if (this.editor.state.selection.empty) return false;
          onRequestComment();
          return true;
        },
      }),
    };
  },
});
