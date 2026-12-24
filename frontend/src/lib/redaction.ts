/** Mirrors `hide_words` in backend/app/ingest/anonymiser.py: whole words, any case, longest first. */
export function hideWords(text: string, words: string[]): string {
  const W = "[\\p{L}\\p{N}_]";
  return [...words]
    .sort((a, b) => b.length - a.length)
    .reduce((result, word) => {
      const escaped = word.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");
      return result.replace(new RegExp(`(?<!${W})${escaped}(?!${W})`, "giu"), "[HIDDEN]");
    }, text);
}

/** Splits text so that tags such as [NAME] can be highlighted. */
export const splitTags = (text: string) =>
  text.split(/(\[[A-Z_]+\])/).map((part, i) => ({ text: part, isTag: i % 2 === 1 }));
