const EXCERPT_LENGTH = 48;

/** The start of a quoted text, cut between words, for a card to say what it is about. */
export function excerpt(quote: string): string {
  const text = quote.replace(/\s+/g, ' ').trim();
  if (text.length <= EXCERPT_LENGTH) return text;
  const cut = text.slice(0, EXCERPT_LENGTH);
  const atWord = cut.lastIndexOf(' ');
  return `${(atWord > EXCERPT_LENGTH / 2 ? cut.slice(0, atWord) : cut).replace(/[\s,;:.]+$/, '')}…`;
}
