/**
 * How a table made from a source says so, and how it stands against it.
 *
 * Under the table, a line says where it was copied from and which rows ("From results.csv, rows 2 to 11"), and,
 * when the source has changed since, says so with the one button that brings the table up to date. A cell whose
 * text is not what was copied is marked, and says what the source has there.
 *
 * The document only holds the link. How it stands comes from outside (`EditorTablePresentation`) and is drawn with
 * decorations, so that a source that was replaced repaints the table without touching the document, its history
 * or its saved form. Each table is drawn from its own link, so a table that was just put in the article, and has
 * not been saved yet, has its line already.
 */
import { Extension } from '@tiptap/core';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';
import { Plugin, PluginKey, type EditorState } from '@tiptap/pm/state';
import { Decoration, DecorationSet } from '@tiptap/pm/view';

import { buttonClassName } from '@/ui/Button';

import type { TableOrigin } from '../schema/table';
import { cellPosition, columnCount, dataRowCount, describeRows, tablesOf, type TableAt } from '../tableModel';
import type { EditorTableLink, EditorTablePresentation } from '../types';

export interface TableViewOptions {
  initialTables: EditorTablePresentation;
  /** Where the source a table was copied from is, as an address. */
  sourceHref: (origin: TableOrigin) => string;
  /** The writer followed the line to the source. */
  onTableSource: (origin: TableOrigin) => void;
  /** The writer asked to bring the table up to date. */
  onTableUpdate: (tableId: string) => void;
}

interface ViewState {
  presentation: EditorTablePresentation;
  decorations: DecorationSet;
}

const tableViewKey = new PluginKey<ViewState>('tableView');

/** A transaction carrying this repaints the tables' links; the document is not changed. */
export function presentTables(state: EditorState, presentation: EditorTablePresentation) {
  return state.tr.setMeta(tableViewKey, presentation).setMeta('addToHistory', false);
}

function element<Tag extends keyof HTMLElementTagNameMap>(tag: Tag, className: string, text?: string): HTMLElementTagNameMap[Tag] {
  const created = document.createElement(tag);
  created.className = className;
  if (text !== undefined) created.textContent = text;
  return created;
}

function sourceLink(name: string, origin: TableOrigin, options: TableViewOptions): HTMLAnchorElement {
  const link = element('a', 'table-link__source', name);
  link.href = options.sourceHref(origin);
  link.addEventListener('click', (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    options.onTableSource(origin);
  });
  return link;
}

function notice(link: EditorTableLink, tableId: string, options: TableViewOptions): HTMLElement {
  const box = element('p', 'table-link__notice');
  box.append(element('span', '', `The source has changed.${link.gone ? ' Some rows or columns this table took are gone from it.' : ''} `));
  const update = element('button', buttonClassName('secondary', 'sm'), 'Update from source');
  update.type = 'button';
  update.addEventListener('click', () => options.onTableUpdate(tableId));
  box.append(update);
  return box;
}

/** The line under a table made from a source. */
function linkWidget(tableId: string, origin: TableOrigin, presentation: EditorTablePresentation, options: TableViewOptions): HTMLElement {
  const link = presentation.links[tableId];
  const name = presentation.sources?.[origin.sourceId];
  const widget = element('div', 'table-link');
  widget.contentEditable = 'false';
  widget.setAttribute('role', 'group');
  widget.setAttribute('aria-label', 'Where this table is from');

  const line = element('p', 'table-link__line');
  if (name === undefined) {
    line.append('The source of this table has been removed, so it stays as it is.');
    widget.append(line);
    return widget;
  }
  line.append('From ', sourceLink(name, origin, options), `, ${describeRows(origin.rows)}. `, element('span', 'table-link__hint', 'Adding a row or column ends the link.'));
  widget.append(line);
  if (link?.state === 'out_of_date') widget.append(notice(link, tableId, options));
  // Nothing to update from, so nothing to do: the writer is told, as plain information.
  else if (link?.gone) widget.append(element('p', 'table-link__info', 'Some rows or columns this table took are gone from the source. The table keeps what it has.'));
  return widget;
}

/** What a cell changed by hand says when it is pointed at. */
function changedTitle(source: string | null): string {
  if (source === null) return 'Changed by hand.';
  return source === '' ? 'Changed by hand; the source has nothing here.' : `Changed by hand; the source says "${source}".`;
}

/** What a screen reader finds after the text of a cell that was changed by hand, where the marking at its edge says nothing. */
function changedMark(title: string): HTMLElement {
  const mark = element('span', 'table-cell__mark');
  mark.setAttribute('role', 'img');
  mark.setAttribute('aria-label', title);
  mark.contentEditable = 'false';
  return mark;
}

/**
 * Marks the cells that were changed by hand. The server counted them in the saved article, and the table may have
 * lost a row or a column since, so each cell is found again by the source's row number and column name.
 */
function changedCells({ table, pos }: TableAt, origin: TableOrigin, link: EditorTableLink): Decoration[] {
  return link.changedByHand.flatMap(({ row, column, source }) => {
    const [dataRow, dataColumn] = [origin.rows.indexOf(link.rows[row] ?? -1), origin.columns.indexOf(link.columns[column] ?? '')];
    if (dataRow < 0 || dataColumn < 0 || dataRow >= dataRowCount(table) || dataColumn >= columnCount(table)) return [];
    const from = cellPosition({ table, pos }, dataRow + 1, dataColumn);
    const to = from + table.child(dataRow + 1).child(dataColumn).nodeSize;
    const title = changedTitle(source);
    return [
      Decoration.node(from, to, { class: 'table-cell--by-hand', title }),
      Decoration.widget(to - 1, () => changedMark(title), { side: 1, marks: [], ignoreSelection: true, key: `changed:${from}:${title}` }),
    ];
  });
}

function draw(doc: ProseMirrorNode, presentation: EditorTablePresentation, options: TableViewOptions): DecorationSet {
  const decorations: Decoration[] = [];
  for (const at of tablesOf(doc)) {
    const origin = at.table.attrs.origin as TableOrigin | null;
    // Until the project's sources are known, a table's source cannot be said to be gone.
    if (!origin || presentation.sources === null) continue;
    const tableId = at.table.attrs.id as string;
    const link = presentation.links[tableId];
    const name = presentation.sources[origin.sourceId];
    decorations.push(
      Decoration.widget(at.pos + at.table.nodeSize, () => linkWidget(tableId, origin, presentation, options), {
        side: -1,
        ignoreSelection: true,
        stopEvent: () => true,
        key: `table:${tableId}:${name ?? ''}:${describeRows(origin.rows)}:${link?.state ?? ''}:${link?.gone ?? ''}`,
      }),
      ...(link ? changedCells(at, origin, link) : []),
    );
  }
  return DecorationSet.create(doc, decorations);
}

export const TableView = Extension.create<TableViewOptions>({
  name: 'tableView',

  addProseMirrorPlugins() {
    const { options } = this;

    return [
      new Plugin<ViewState>({
        key: tableViewKey,
        state: {
          init: (_config, state) => ({ presentation: options.initialTables, decorations: draw(state.doc, options.initialTables, options) }),
          apply(transaction, previous) {
            const presentation = (transaction.getMeta(tableViewKey) as EditorTablePresentation | undefined) ?? previous.presentation;
            if (presentation === previous.presentation && !transaction.docChanged) return previous;
            return { presentation, decorations: draw(transaction.doc, presentation, options) };
          },
        },
        props: {
          decorations: (state) => tableViewKey.getState(state)?.decorations,
        },
      }),
    ];
  },
});
