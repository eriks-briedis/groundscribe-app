import { useEffect, useRef, useState, type DragEvent, type ReactNode } from 'react';

import { Button } from '@/ui/Button';
import { Icon } from '@/ui/Icon';

import { carriesFiles, filesFromDrop } from './fileDrop';
import { FilePickerButton } from './FilePickerButton';

import './drop-zone.css';

interface DropProps {
  onFiles: (files: File[]) => void;
}

/** The large target of the Sources screen: where to drop, and the buttons for those who do not. */
function LargeDropZone({ onFiles, onPaste }: DropProps & { onPaste: () => void }) {
  const [over, setOver] = useState(false);
  // Entering a child fires `dragenter` before the parent's `dragleave`, so only the last leave counts.
  const depth = useRef(0);

  const enter = (event: DragEvent) => {
    if (!carriesFiles(event.dataTransfer)) return;
    depth.current += 1;
    setOver(true);
  };
  const leave = (event: DragEvent) => {
    if (!carriesFiles(event.dataTransfer)) return;
    depth.current = Math.max(0, depth.current - 1);
    if (depth.current === 0) setOver(false);
  };
  const dragOver = (event: DragEvent) => {
    if (!carriesFiles(event.dataTransfer)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
  };
  const drop = (event: DragEvent) => {
    if (!carriesFiles(event.dataTransfer)) return;
    event.preventDefault();
    depth.current = 0;
    setOver(false);
    void filesFromDrop(event.dataTransfer).then(onFiles);
  };

  return (
    // The area is a target for a pointer only: the buttons are how everyone else adds files.
    <div
      className={over ? 'drop-zone drop-zone--over' : 'drop-zone'}
      onDragEnter={enter}
      onDragLeave={leave}
      onDragOver={dragOver}
      onDrop={drop}
    >
      <Icon name="upload" size={30} />
      <div className="drop-zone__text">
        <strong>Drop files here</strong>
        <span className="muted">Markdown, text, PDF, Word, CSV. Other types are stored and can be cited by hand.</span>
      </div>
      <div className="drop-zone__actions">
        <FilePickerButton label="Choose files" multiple variant="primary" size="lg" onFiles={onFiles} />
        <Button variant="secondary" size="lg" onClick={onPaste}>
          Paste text
        </Button>
      </div>
    </div>
  );
}

/**
 * Files dropped anywhere in the window.
 *
 * Listens on the window in the capture phase, so a drop is taken before the
 * editor under it sees it and nothing is inserted into the article. A drag of
 * anything but files is not touched, which leaves dragging text inside the
 * editor as it was.
 */
function PageDropZone({ onFiles, overlayText, children }: DropProps & { overlayText: string; children: ReactNode }) {
  const [dragging, setDragging] = useState(false);
  const latest = useRef(onFiles);
  latest.current = onFiles;

  useEffect(() => {
    let depth = 0;
    const enter = (event: globalThis.DragEvent) => {
      if (!carriesFiles(event.dataTransfer)) return;
      depth += 1;
      setDragging(true);
    };
    const leave = (event: globalThis.DragEvent) => {
      if (!carriesFiles(event.dataTransfer)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDragging(false);
    };
    // Without this the browser refuses the drop and opens the file instead.
    const over = (event: globalThis.DragEvent) => {
      if (!carriesFiles(event.dataTransfer) || !event.dataTransfer) return;
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = 'copy';
    };
    const drop = (event: globalThis.DragEvent) => {
      if (!carriesFiles(event.dataTransfer) || !event.dataTransfer) return;
      event.preventDefault();
      event.stopPropagation();
      depth = 0;
      setDragging(false);
      void filesFromDrop(event.dataTransfer).then((files) => latest.current(files));
    };
    const handlers = { dragenter: enter, dragleave: leave, dragover: over, drop } as const;
    for (const [name, handler] of Object.entries(handlers)) window.addEventListener(name, handler as EventListener, true);
    return () => {
      for (const [name, handler] of Object.entries(handlers)) window.removeEventListener(name, handler as EventListener, true);
    };
  }, []);

  return (
    <>
      {children}
      {dragging ? (
        <div className="drop-overlay" aria-hidden="true">
          <div className="drop-overlay__card">
            <Icon name="upload" size={30} />
            <strong>{overlayText}</strong>
          </div>
        </div>
      ) : null}
    </>
  );
}

type SourceDropZoneProps =
  | (DropProps & { variant: 'large'; onPaste: () => void })
  | (DropProps & { variant: 'page'; overlayText: string; children: ReactNode });

/** Where files are dropped to become sources: a large target on the Sources screen, the whole window elsewhere. */
export function SourceDropZone(props: SourceDropZoneProps) {
  if (props.variant === 'large') return <LargeDropZone onFiles={props.onFiles} onPaste={props.onPaste} />;
  return (
    <PageDropZone onFiles={props.onFiles} overlayText={props.overlayText}>
      {props.children}
    </PageDropZone>
  );
}
