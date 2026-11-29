/**
 * How proposed edits look in the article, and what their buttons do.
 *
 * A proposal is only drawn: the text it would replace is struck through and
 * what would stand there is shown after it, with Accept and Reject. The
 * document is not changed, so nothing is saved or undone by looking at one.
 *
 * Each proposal is resolved against the document as it is now, every time it
 * changes. One whose target is gone or reads differently is not drawn; it is
 * reported once as stale, so a late answer never lands on text the author
 * has since changed.
 */
import { Extension } from '@tiptap/core';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';
import { Plugin, PluginKey, type EditorState, type Transaction } from '@tiptap/pm/state';
import { Decoration, DecorationSet } from '@tiptap/pm/view';

import { resolveAnchor, resolveBlocks } from '../anchors';
import { markdownToDocument, markdownTextBlocks } from '../markdown';
import { schema } from '../schema/schema';
import type { EditorProposal, ProposalChoice } from '../types';

export interface ProposalViewOptions {
  onProposalChoice: (proposalId: string, choice: ProposalChoice) => void;
  /** Proposals whose target no longer reads as it did. Each is reported once, until it resolves again. */
  onProposalsStale: (proposalIds: string[]) => void;
}

interface ViewState {
  proposals: readonly EditorProposal[];
  decorations: DecorationSet;
  stale: readonly string[];
}

const proposalViewKey = new PluginKey<ViewState>('proposalView');

export const PROPOSAL_DOM_ATTRIBUTE = 'data-proposal-id';

/** Makes the transaction draw these proposals. It does not change the document, so it is not a step in the history. */
export function presentProposals(transaction: Transaction, proposals: readonly EditorProposal[]): Transaction {
  return transaction.setMeta(proposalViewKey, proposals).setMeta('addToHistory', false);
}

/** The proposals drawn now, or `null` in a state without this plugin. */
export function currentProposals(state: EditorState): readonly EditorProposal[] | null {
  return proposalViewKey.getState(state)?.proposals ?? null;
}

function element<Tag extends keyof HTMLElementTagNameMap>(tag: Tag, className: string, text?: string): HTMLElementTagNameMap[Tag] {
  const created = document.createElement(tag);
  created.className = className;
  if (text !== undefined) created.textContent = text;
  return created;
}

function button(proposal: EditorProposal, choice: ProposalChoice, onChoice: ProposalViewOptions['onProposalChoice']): HTMLButtonElement {
  const word = choice === 'accept' ? 'Accept' : proposal.number === null ? 'Ignore' : 'Reject';
  const pressed = element('button', `proposal__button proposal__button--${choice}`, word);
  pressed.type = 'button';
  pressed.setAttribute('aria-label', proposal.number === null ? `${word} suggestion` : `${word} edit ${proposal.number}`);
  pressed.addEventListener('click', () => onChoice(proposal.id, choice));
  return pressed;
}

function controls(proposal: EditorProposal, onChoice: ProposalViewOptions['onProposalChoice']): HTMLElement {
  const group = element('span', 'proposal__controls');
  if (proposal.number === null) group.append(element('span', 'proposal__tag', 'Suggestion'));
  group.append(button(proposal, 'accept', onChoice), button(proposal, 'reject', onChoice));
  return group;
}

/** The new text of a range, as plain text: formatting is not shown until the edit is accepted. */
function inlineWidget(proposal: EditorProposal, onChoice: ProposalViewOptions['onProposalChoice']): HTMLElement {
  const widget = element('span', 'proposal');
  widget.setAttribute(PROPOSAL_DOM_ATTRIBUTE, proposal.id);
  widget.contentEditable = 'false';
  const added = markdownTextBlocks(proposal.replacement).join(' ');
  widget.append(
    added === '' ? element('ins', 'proposal__added proposal__added--none', 'Removed') : element('ins', 'proposal__added', added),
    controls(proposal, onChoice),
  );
  return widget;
}

function renderedBlock(node: ProseMirrorNode): HTMLElement {
  const level = node.type.name === 'heading' ? Math.min(Number(node.attrs.level) || 1, 3) : 0;
  return element(level > 0 ? (`h${level}` as 'h1') : 'p', 'proposal__block', node.textContent);
}

/** The new blocks, shown after the last block they replace. */
function blocksWidget(proposal: EditorProposal, onChoice: ProposalViewOptions['onProposalChoice']): HTMLElement {
  const widget = element('div', 'proposal proposal--blocks');
  widget.setAttribute(PROPOSAL_DOM_ATTRIBUTE, proposal.id);
  widget.contentEditable = 'false';
  const added = element('div', 'proposal__added proposal__added--blocks');
  const blocks: HTMLElement[] = [];
  schema.nodeFromJSON(markdownToDocument(proposal.replacement)).descendants((node) => {
    if (!node.isTextblock) return true;
    blocks.push(renderedBlock(node));
    return false;
  });
  const empty = blocks.every((block) => block.textContent === '');
  added.append(...(empty ? [element('p', 'proposal__block', 'Removed')] : blocks));
  widget.append(added, controls(proposal, onChoice));
  return widget;
}

interface Drawing {
  decorations: Decoration[];
  /** Whether the proposal's target was found. */
  placed: boolean;
}

function drawRange(doc: ProseMirrorNode, proposal: EditorProposal & { target: { kind: 'range' } }, onChoice: ProposalViewOptions['onProposalChoice']): Drawing {
  const resolution = resolveAnchor(doc, proposal.target.anchor);
  if (resolution.status === 'stale') return { decorations: [], placed: false };
  const { from, to } = resolution;
  const decorations = [
    Decoration.widget(to, () => inlineWidget(proposal, onChoice), {
      // After the comment's badge, which sits at the same place.
      side: 1,
      marks: [],
      ignoreSelection: true,
      stopEvent: () => true,
      key: `proposal:${proposal.id}:${proposal.number}:${proposal.replacement}`,
    }),
  ];
  if (from < to) decorations.unshift(Decoration.inline(from, to, { class: 'proposal-removed', [PROPOSAL_DOM_ATTRIBUTE]: proposal.id }));
  return { decorations, placed: true };
}

function drawBlocks(doc: ProseMirrorNode, proposal: EditorProposal & { target: { kind: 'blocks' } }, onChoice: ProposalViewOptions['onProposalChoice']): Drawing {
  const { blockIds, quote } = proposal.target;
  const resolution = resolveBlocks(doc, blockIds, quote);
  if (resolution.status === 'stale') return { decorations: [], placed: false };
  const { from, to } = resolution;
  const decorations: Decoration[] = [];
  doc.nodesBetween(from, to, (node, pos) => {
    if (!node.isTextblock) return true;
    decorations.push(Decoration.node(pos, pos + node.nodeSize, { class: 'proposal-removed proposal-removed--block', [PROPOSAL_DOM_ATTRIBUTE]: proposal.id }));
    return false;
  });
  decorations.push(
    Decoration.widget(to, () => blocksWidget(proposal, onChoice), {
      side: 1,
      marks: [],
      ignoreSelection: true,
      stopEvent: () => true,
      key: `proposal:${proposal.id}:${proposal.number}:${proposal.replacement}`,
    }),
  );
  return { decorations, placed: true };
}

function draw(doc: ProseMirrorNode, proposals: readonly EditorProposal[], onChoice: ProposalViewOptions['onProposalChoice']) {
  const decorations: Decoration[] = [];
  const stale: string[] = [];
  for (const proposal of proposals) {
    const { target } = proposal;
    const drawing =
      target.kind === 'range'
        ? drawRange(doc, { ...proposal, target }, onChoice)
        : drawBlocks(doc, { ...proposal, target }, onChoice);
    decorations.push(...drawing.decorations);
    if (!drawing.placed) stale.push(proposal.id);
  }
  return { decorations: DecorationSet.create(doc, decorations), stale };
}

export const ProposalView = Extension.create<ProposalViewOptions>({
  name: 'proposalView',

  addProseMirrorPlugins() {
    const { onProposalChoice, onProposalsStale } = this.options;

    return [
      new Plugin<ViewState>({
        key: proposalViewKey,
        state: {
          init: (_config, state) => ({ proposals: [], decorations: DecorationSet.create(state.doc, []), stale: [] }),
          apply(transaction, previous) {
            const proposals = (transaction.getMeta(proposalViewKey) as readonly EditorProposal[] | undefined) ?? previous.proposals;
            if (proposals === previous.proposals && !transaction.docChanged) return previous;
            return { proposals, ...draw(transaction.doc, proposals, onProposalChoice) };
          },
        },
        props: {
          decorations: (state) => proposalViewKey.getState(state)?.decorations,
        },
        view() {
          const reported = new Set<string>();
          return {
            update(view) {
              const stale = new Set(proposalViewKey.getState(view.state)?.stale ?? []);
              for (const id of reported) if (!stale.has(id)) reported.delete(id);
              const fresh = [...stale].filter((id) => !reported.has(id));
              if (fresh.length === 0) return;
              for (const id of fresh) reported.add(id);
              onProposalsStale(fresh);
            },
          };
        },
      }),
    ];
  },
});
