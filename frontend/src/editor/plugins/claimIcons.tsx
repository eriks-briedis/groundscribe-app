/**
 * The state icon drawn after a claim, as plain DOM.
 *
 * Decorations are built outside React, so the application's icons are
 * rendered once into detached templates and cloned from there.
 */
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';

import { CLAIM_STATES, type ClaimStateMeta } from '@/ui/claimStates';
import { Icon } from '@/ui/Icon';

import type { EditorClaimState } from '../types';

export const EDITOR_CLAIM_STATES: Record<EditorClaimState, ClaimStateMeta> = {
  ...CLAIM_STATES,
  resolved: { label: 'Resolved', icon: 'check' },
};

function renderTemplates(): Map<string, Element> {
  const host = document.createElement('div');
  const root = createRoot(host);
  flushSync(() => {
    root.render(
      Object.entries(EDITOR_CLAIM_STATES).map(([state, meta]) => (
        <span key={state} data-state={state}>
          <Icon name={meta.icon} size={13} strokeWidth={2.4} label={meta.label} />
        </span>
      )),
    );
  });
  const templates = new Map<string, Element>();
  for (const wrapper of host.children) {
    const icon = wrapper.firstElementChild;
    if (icon) templates.set(wrapper.getAttribute('data-state') ?? '', icon.cloneNode(true) as Element);
  }
  root.unmount();
  return templates;
}

const templates = renderTemplates();

export function claimIconElement(state: EditorClaimState): Node {
  const template = templates.get(state);
  if (!template) throw new Error(`No icon for claim state "${state}"`);
  return template.cloneNode(true);
}
