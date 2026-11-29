import { useEffect, useRef } from 'react';

/** The text that has arrived so far, read-only, scrolled to its end as more comes. */
export function StreamPreview({ text, label }: { text: string; label: string }) {
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [text]);
  return (
    // Focusable, so that the keyboard can scroll it.
    <pre ref={box} className="stream-preview" tabIndex={0} aria-label={label}>
      {text}
    </pre>
  );
}
