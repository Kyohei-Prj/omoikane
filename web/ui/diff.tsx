import type { ReactNode } from "react";

export type DiffLine = { kind: "same" | "add" | "del"; text: string };

const CELL_BUDGET = 4_000_000;

export function diffLines(before: string, after: string): DiffLine[] {
  const a = before.split("\n");
  const b = after.split("\n");
  if (a.length * b.length > CELL_BUDGET) return [{ kind: "del", text: before }, { kind: "add", text: after }];
  const table = lcsTable(a, b);
  const out: DiffLine[] = [];
  walk(a, b, table, out);
  return out;
}

function lcsTable(a: string[], b: string[]): number[][] {
  const table: number[][] = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      table[i][j] = a[i] === b[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
    }
  }
  return table;
}

function walk(a: string[], b: string[], table: number[][], out: DiffLine[]): void {
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { out.push({ kind: "same", text: a[i] }); i++; j++; }
    else if (table[i + 1][j] >= table[i][j + 1]) { out.push({ kind: "del", text: a[i] }); i++; }
    else { out.push({ kind: "add", text: b[j] }); j++; }
  }
  while (i < a.length) { out.push({ kind: "del", text: a[i] }); i++; }
  while (j < b.length) { out.push({ kind: "add", text: b[j] }); j++; }
}

export function DiffView({ lines }: { lines: DiffLine[] }): ReactNode {
  return (
    <pre className="diff-view" aria-label="差分">
      {lines.map((line, index) => (
        <div key={index} className={`diff-line ${line.kind}`}>
          <span className="diff-mark">{line.kind === "add" ? "+" : line.kind === "del" ? "-" : " "}</span>
          <span>{line.text === "" ? " " : line.text}</span>
        </div>
      ))}
    </pre>
  );
}