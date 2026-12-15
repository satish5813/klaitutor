import katex from "katex";
import type { ReactNode } from "react";

// $$..$$ and \[..\] display; \(..\) inline; $..$ inline only when it holds TeX (so "$5 and $10" stays text).
const RE = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$(?=\S)([^$\n]+?)(?<=\S)\$/g;

/** Plain text with `inline code` shown in a code font. */
function Txt({ s }: { s: string }) {
  if (!s.includes("`")) return <>{s}</>;
  return <>{s.split(/`([^`\n]+)`/).map((x, i) => i % 2 ? <code key={i} className="rounded bg-ink/5 px-1 font-mono text-[0.92em]">{x}</code> : x)}</>;
}

/** Text with its maths typeset by KaTeX. KaTeX escapes everything it emits and `trust` stays off, so course text cannot inject markup. */
export function M({ t }: { t?: string | null }) {
  if (!t) return null;
  if (!/[\\$]/.test(t)) return <Txt s={t} />;
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of t.matchAll(RE)) {
    const [whole, dd, br, pa, sd] = m;
    if (sd !== undefined && !/[\\^_={}]/.test(sd)) continue;
    const display = dd !== undefined || br !== undefined;
    out.push(<Txt key={`t${last}`} s={t.slice(last, m.index)} />);
    out.push(<span key={m.index} className={display ? "my-2 block overflow-x-auto overflow-y-hidden py-1 text-center" : undefined}
      dangerouslySetInnerHTML={{ __html: katex.renderToString(dd ?? br ?? pa ?? sd, { displayMode: display, throwOnError: false, strict: "ignore" }) }} />);
    last = m.index + whole.length;
  }
  out.push(<Txt key={`t${last}`} s={t.slice(last)} />);
  return <>{out}</>;
}

/** The same text for speech and plain labels: maths without its delimiters. */
export const plain = (t: string) => t.replace(RE, (w, a, b, c, d) => a ?? b ?? c ?? d ?? w);
