interface QuotedText {
  before: string;
  quote: string;
  after: string;
}

/** The text with every run of whitespace as one space, and where each of its characters was. */
function squashed(text: string): { flat: string; origins: number[] } {
  let flat = '';
  const origins: number[] = [];
  for (let at = 0; at < text.length; at += 1) {
    const isSpace = /\s/.test(text.charAt(at));
    if (isSpace && flat.endsWith(' ')) continue;
    flat += isSpace ? ' ' : text.charAt(at);
    origins.push(at);
  }
  return { flat, origins };
}

/**
 * The text cut around `quote`, found after both are read with each run of
 * whitespace as one space. `null` when the quote is not in the text.
 */
export function splitAtQuote(text: string, quote: string): QuotedText | null {
  const wanted = quote.replace(/\s+/g, ' ').trim();
  if (wanted === '') return null;
  const { flat, origins } = squashed(text);
  const found = flat.indexOf(wanted);
  const first = origins[found];
  const last = origins[found + wanted.length - 1];
  if (found < 0 || first === undefined || last === undefined) return null;
  return { before: text.slice(0, first), quote: text.slice(first, last + 1), after: text.slice(last + 1) };
}
