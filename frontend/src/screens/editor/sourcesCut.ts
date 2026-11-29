/** Said when the sources were longer than what could be sent to the model with the request. */
export const sourcesCutSentence = (what: 'draft' | 'revision') => `Not all source text fitted, so the ${what} may miss parts of your sources.`;
