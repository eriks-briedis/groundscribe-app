import { Extension } from '@tiptap/core';

export interface ShortcutOptions {
  onRequestLink: () => void;
  onRequestComment: () => void;
}

/** Shortcuts whose action lives in the interface around the editor rather than in the document. */
export const Shortcuts = Extension.create<ShortcutOptions>({
  name: 'shortcuts',

  addKeyboardShortcuts() {
    return {
      'Mod-k': () => {
        this.options.onRequestLink();
        return true;
      },
      'Mod-Alt-m': () => {
        if (this.editor.state.selection.empty) return false;
        this.options.onRequestComment();
        return true;
      },
    };
  },
});
