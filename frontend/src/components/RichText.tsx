/** Plain text with ```fenced``` and `inline` code. No HTML is ever interpreted. */
export function RichText({ text }: { text: string }) {
  return text.split(/```[^\n`]*\n?([\s\S]*?)```/).map((part, i) =>
    i % 2 === 1 ? (
      <pre key={i} className="my-3 relative overflow-x-auto rounded-md bg-muted p-4 font-mono text-sm font-normal">
        <code>{part.trimEnd()}</code>
      </pre>
    ) : (
      <span key={i} className="whitespace-pre-wrap">
        {part.split(/`([^`\n]+)`/).map((piece, j) =>
          j % 2 === 1 ? (
            <code key={j} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[0.9em]">{piece}</code>
          ) : (
            piece
          ),
        )}
      </span>
    ),
  );
}
