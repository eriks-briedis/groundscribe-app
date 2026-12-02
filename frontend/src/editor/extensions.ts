import type { Extensions } from '@tiptap/core';
import { Placeholder } from '@tiptap/extensions';

import { BlockIds } from './blockIds';
import { AnnotationPaste } from './plugins/annotationPaste';
import { AnnotationView, type AnnotationViewOptions } from './plugins/annotationView';
import { BlurredSelection } from './plugins/blurredSelection';
import { BrowserSelection } from './plugins/browserSelection';
import { MarkdownPaste } from './plugins/markdownPaste';
import { PassageFlash } from './plugins/passageFlash';
import { ProposalView, type ProposalViewOptions } from './plugins/proposalView';
import { Shortcuts, type ShortcutOptions } from './plugins/shortcuts';
import { TableEditing } from './plugins/tableEditing';
import { TableView, type TableViewOptions } from './plugins/tableView';
import { schemaExtensions } from './schema/extensions';

export const PLACEHOLDER = 'Start writing, or paste a draft.';

export type EditorBehaviour = AnnotationViewOptions & ShortcutOptions & ProposalViewOptions & TableViewOptions;

/** The schema plus everything the live editor does on top of it. */
export function editorExtensions(behaviour: EditorBehaviour): Extensions {
  return [
    ...schemaExtensions,
    BlockIds,
    TableEditing,
    TableView.configure(behaviour),
    AnnotationPaste,
    MarkdownPaste,
    BlurredSelection,
    BrowserSelection,
    PassageFlash,
    AnnotationView.configure(behaviour),
    ProposalView.configure(behaviour),
    Shortcuts.configure(behaviour),
    Placeholder.configure({ placeholder: PLACEHOLDER }),
  ];
}
