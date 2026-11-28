import type { StoredDocument } from '@/api/projects';

interface Node {
  type?: string;
  attrs?: { id?: string; level?: number };
  content?: Node[];
}

function collect(node: Node, levels: Map<string, number>): void {
  if (node.type === 'heading' && node.attrs?.id !== undefined && node.attrs.level !== undefined) {
    levels.set(node.attrs.id, node.attrs.level);
  }
  for (const child of node.content ?? []) collect(child, levels);
}

/** The level of each heading by block id: a diff names a block's type, not its level. */
export function headingLevels(document: StoredDocument): Map<string, number> {
  const levels = new Map<string, number>();
  collect(document, levels);
  return levels;
}
