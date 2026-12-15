import { Badge } from "./ui";
import { M } from "@/components/math";

type Step = { say: string; sql?: string; calc?: string; result?: string };
export type Lesson = {
  title?: string; what?: string; why?: string; where_used?: string[]; target?: string; prerequisites?: string[]; analogy?: string;
  worked_example?: { steps?: Step[] }; failure_mode?: string; industry_task?: string; hints?: string[]; independent_application?: string;
  solution?: string; recap?: string[]; illustrative?: boolean; source_refs?: { source: string; page: number | null; note?: string }[];
  key_terms?: { term: string; meaning: string }[]; tables?: TableT[]; diagrams?: DiagramT[];
  explanations?: { lens: string; text: string }[]; mistakes?: { mistake: string; fix: string }[]; written_by?: string;
  outcomes?: { text: string; co: string; btl: number }[]; sections?: PageSection[];
  needed_for?: { week: string; topic: string; use: string }[]; refresher_of?: string;
};
type Block = { kind: "p" | "formula" | "worked"; text: string } | { kind: "list"; items: string[] } | ({ kind: "table" } & TableT)
  | { kind: "visual"; title: string; text: string } | { kind: "figure"; src: string; caption: string } | { kind: "code"; language: string; code: string; flow: string[]; output: string };
type PageSection = { ref: string; big_idea: string; analogy: string; ask: string[]; mistakes: string[]; blocks: Block[];
  case: { industry: string; who: string; illustrative: boolean; situation: string; helps: string; decision: string } | null };
const LEVEL = ["", "Remember", "Understand", "Apply", "Analyse", "Evaluate", "Create"];
type TableT = { title: string; columns: string[]; rows: string[][] };
type DiagramT = { kind: "flow" | "cycle" | "tree"; title: string; nodes: { label: string; detail?: string; parent?: number }[] };

function Sec({ title, children, id }: { title: string; children: React.ReactNode; id?: string }) {
  return <section id={id} className="mt-7 scroll-mt-24"><h3 className="text-lg font-semibold text-ink">{title}</h3><div className="mt-2 leading-relaxed">{children}</div></section>;
}

/** Older drafts split "1." from its step: join them and drop the typed numbers, the list numbers them. */
function cleanSteps(steps: Step[]) {
  const out: Step[] = [];
  let carry = "";
  for (const s of steps) {
    if (/^(step\s*)?\d+[.):]?$/i.test(s.say.trim()) && !s.sql && !s.calc) { carry = s.say; continue; }
    out.push({ ...s, say: `${carry} ${s.say}`.trim().replace(/^(step\s*)?\d+[.):]\s*/i, "") });
    carry = "";
  }
  return out;
}

function DataTable({ t }: { t: TableT }) {
  return (
    <figure className="mt-4 overflow-x-auto">
      {t.title && <figcaption className="mb-2 text-sm font-semibold">{t.title}</figcaption>}
      <table className="w-full border-collapse overflow-hidden rounded-xl text-sm">
        <thead><tr>{t.columns.map((c) => <th key={c} scope="col" className="bg-ink px-3 py-2 text-left font-semibold text-white"><M t={c} /></th>)}</tr></thead>
        <tbody>{t.rows.map((r, i) => <tr key={i} className="odd:bg-white even:bg-canvas">{r.map((c, j) => <td key={j} className={`border-t border-line px-3 py-2 align-top ${j === 0 ? "font-medium" : ""}`}><M t={c} /></td>)}</tr>)}</tbody>
      </table>
    </figure>
  );
}

function Box({ n, label, detail, strong, children }: { n?: number; label: string; detail?: string; strong?: boolean; children?: React.ReactNode }) {
  return (
    <div className={`h-full rounded-xl border-2 px-3 py-2.5 ${strong ? "border-ink bg-ink text-white" : "border-teal/40 bg-white"}`}>
      <p className="flex items-start gap-2 font-semibold leading-snug">
        {n !== undefined && <span aria-hidden="true" className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-teal text-[11px] text-white">{n}</span>}<M t={label} /></p>
      {detail && <p className={`mt-1 text-sm leading-snug ${strong ? "text-white/80" : "text-muted"}`}><M t={detail} /></p>}
      {children}
    </div>
  );
}

type Kid = readonly [DiagramT["nodes"][number], number];
function Kids({ of, kids, depth = 0 }: { of: number; kids: (p: number) => Kid[]; depth?: number }) {
  const list = depth < 4 ? kids(of) : [];
  if (!list.length) return null;
  return <ul className="mt-2 space-y-1.5 border-l-2 border-teal/30 pl-3 text-sm">{list.map(([c, j]) => (
    <li key={j}><b>{c.label}</b>{c.detail && <span className="text-muted">: {c.detail}</span>}<Kids of={j} kids={kids} depth={depth + 1} /></li>))}</ul>;
}

export function Diagram({ d }: { d: DiagramT }) {
  const desc = d.nodes.map((n, i) => `${i + 1}. ${n.label}${n.detail ? `: ${n.detail}` : ""}`).join("; ");
  const branches = d.nodes.some((n, i) => i > 0 && n.parent !== undefined && n.parent >= 0 && n.parent !== i - 1);
  if (d.kind === "tree" || branches) {
    const root = d.nodes.findIndex((n) => (n.parent ?? -1) < 0), kids = (p: number) => d.nodes.map((n, i) => [n, i] as const).filter(([n, i]) => n.parent === p && i !== p);
    const r = Math.max(root, 0), first = kids(r);
    const top = first.length === 1 && kids(first[0][1]).length > 1 ? kids(first[0][1]) : first;
    const lead = top === first ? null : first[0][0];
    return (
      <figure className="mt-4 rounded-2xl bg-canvas p-4" aria-label={`${d.title}: ${desc}`}>
        <figcaption className="mb-3 text-sm font-semibold">{d.title}</figcaption>
        <div className="mx-auto max-w-xs text-center"><Box label={d.nodes[r].label} detail={d.nodes[r].detail} strong /></div>
        <div aria-hidden="true" className="mx-auto h-4 w-0.5 bg-teal/50" />
        {lead && <><div className="mx-auto max-w-xs text-center"><Box label={lead.label} detail={lead.detail} /></div><div aria-hidden="true" className="mx-auto h-4 w-0.5 bg-teal/50" /></>}
        <div className="grid gap-3 border-t-2 border-teal/50 pt-4 sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]">
          {top.map(([n, i]) => (
            <Box key={i} label={n.label} detail={n.detail}><Kids of={i} kids={kids} /></Box>
          ))}
        </div>
      </figure>
    );
  }
  return (
    <figure className="mt-4 rounded-2xl bg-canvas p-4" aria-label={`${d.title}: ${desc}`}>
      <figcaption className="mb-3 text-sm font-semibold">{d.title}{d.kind === "cycle" && <span className="font-normal text-muted"> (repeats)</span>}</figcaption>
      <ol className="flex flex-col items-stretch gap-1 md:flex-row md:flex-wrap md:items-center">
        {d.nodes.map((n, i) => (
          <li key={i} className="flex flex-col items-center gap-1 md:flex-row md:items-stretch">
            <div className="w-full md:w-44"><Box n={i + 1} label={n.label} detail={n.detail} /></div>
            {(i < d.nodes.length - 1 || d.kind === "cycle") && <span aria-hidden="true" className="px-1 text-xl font-bold text-teal md:self-center">{i < d.nodes.length - 1 ? <><span className="md:hidden">↓</span><span className="hidden md:inline">→</span></> : "↺ 1"}</span>}
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** A drawn diagram from the source, shown as an image so nothing in it runs. */
export function Figure({ src, caption }: { src: string; caption?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- embedded data: images from approved material; next/image does not apply
  return <figure className="my-4 rounded-xl border border-line bg-white p-3"><img src={src} alt={caption || "Diagram"} className="mx-auto max-h-[28rem] w-auto max-w-full" />{caption && <figcaption className="mt-2 text-center text-sm text-muted">{caption}</figcaption>}</figure>;
}

/** Renders a structured lesson. `showSolution` hides the solution behind a disclosure for learners. */
function BlockView({ b }: { b: Block }) {
  switch (b.kind) {
    case "formula": return <p className="my-3 overflow-x-auto rounded-xl bg-canvas px-4 py-3 text-center font-medium tracking-wide"><M t={b.text} /></p>;
    case "worked": return (
      <div className="my-4 rounded-xl border-2 border-teal/40 bg-white p-4"><p className="mb-1 font-semibold text-teal-strong">Example</p><p><M t={b.text} /></p></div>);
    case "figure": return <Figure src={b.src} caption={b.caption} />;
    case "list": return <ul className="my-2 list-disc space-y-1 pl-5">{b.items.map((x, i) => <li key={i}><M t={x} /></li>)}</ul>;
    case "table": return <DataTable t={b} />;
    case "visual": return (
      <p className="my-3 rounded-xl border border-line bg-white p-3 text-sm"><span className="font-semibold">{b.title || "Chart"}: what it shows.</span> <M t={b.text} /></p>);
    case "code": return (
      <details className="my-3 rounded-xl border border-line bg-white p-3">
        <summary className="cursor-pointer font-semibold">Code{b.language ? ` (${b.language})` : ""}: {b.flow.length ? `${b.flow.length} steps` : "show"}, with the verified output</summary>
        {b.flow.length > 0 && <Diagram d={{ kind: "flow", title: "How the code runs", nodes: b.flow.map((f) => ({ label: f })) }} />}
        <pre className="mt-2 overflow-x-auto rounded-lg bg-ink p-3 text-xs text-white"><code>{b.code}</code></pre>
        {b.output && <><p className="mt-2 text-xs font-semibold">Expected output</p><pre className="mt-1 overflow-x-auto rounded-lg bg-canvas p-3 text-xs"><code>{b.output}</code></pre></>}
      </details>);
    default: return <p className="my-2"><M t={b.text} /></p>;
  }
}

/** Notes taken from the course page: per section, what it is, what it is used for, how it is used (in page order), mistakes. */
function PageLesson({ L, lang }: { L: Lesson; lang: string }) {
  return (
    <article lang={lang} className="max-w-3xl">
      <h2 className="text-2xl font-bold">{L.title}</h2>
      {!!L.outcomes?.length && (
        <div className="mt-4 rounded-xl border-l-4 border-teal bg-teal/10 p-4"><p className="font-semibold">By the end you can</p>
          <ul className="mt-1 space-y-1">{L.outcomes.map((o) => <li key={o.text}><M t={o.text} /> <span className="text-xs text-muted">({o.co}, {LEVEL[o.btl]} level L{o.btl})</span></li>)}</ul></div>
      )}
      {L.sections!.map((s) => (
        <section key={s.ref} className="mt-8 border-t border-line pt-5">
          <p className="text-xs text-muted">Course page, section {s.ref.split(" ")[0]}</p>
          <h3 className="text-xl font-bold">{s.ref.replace(/^\d+\.\d+\s*/, "")}</h3>
          <Sec title="What it is"><p className="text-[1.05rem]"><M t={s.big_idea} /></p>
            {s.analogy && <p className="mt-3 rounded-xl bg-lavender p-4"><span className="font-semibold">Think of it like this.</span> <M t={s.analogy} /></p>}</Sec>
          {s.case && (
            <Sec title="What it is used for">
              <p className="text-sm text-muted">{s.case.industry}{s.case.who ? `: ${s.case.who}` : ""}{s.case.illustrative ? " (illustrative scenario)" : ""}</p>
              <dl className="mt-2 grid gap-2 sm:grid-cols-3">
                {([["The situation", s.case.situation], ["How this helps", s.case.helps], ["Decision and value", s.case.decision]] as const).filter(([, v]) => v).map(([k, v]) => (
                  <div key={k} className="rounded-xl border border-line bg-white p-3"><dt className="font-semibold text-teal-strong">{k}</dt><dd className="mt-1 text-sm"><M t={v} /></dd></div>))}
              </dl>
              {s.ask.length > 0 && <><p className="mt-3 font-semibold">Questions a manager should ask</p><ul className="list-disc pl-5">{s.ask.map((a) => <li key={a}><M t={a} /></li>)}</ul></>}
            </Sec>
          )}
          {s.blocks.length > 0 && <Sec title="How it is used">{s.blocks.map((b, i) => <BlockView key={i} b={b} />)}</Sec>}
          {s.mistakes.length > 0 && (
            <Sec title="Common mistakes to avoid"><ul className="space-y-1.5">{s.mistakes.map((m) => <li key={m} className="flex gap-2"><span aria-hidden="true" className="font-bold text-st-support">!</span><M t={m} /></li>)}</ul></Sec>
          )}
        </section>
      ))}
      {L.written_by && <p className="mt-8 text-xs text-muted">{L.written_by}.</p>}
    </article>
  );
}

export function LessonView({ lesson, lang = "en" }: { lesson: Lesson; lang?: string }) {
  if (lesson.sections?.length) return <PageLesson L={lesson} lang={lang} />;
  const L = lesson, steps = cleanSteps(L.worked_example?.steps ?? []);
  return (
    <article lang={lang} className="max-w-3xl">
      <h2 className="text-2xl font-bold">{L.title}</h2>
      {L.illustrative && <p className="mt-1"><Badge tone="demo">Illustrative numbers</Badge></p>}
      {L.target && <p className="mt-4 rounded-xl border-l-4 border-teal bg-teal/10 p-4"><b>By the end you can:</b> <M t={L.target} /></p>}
      {L.refresher_of && <p className="mt-1 text-sm text-muted">A short refresher from the earlier course {L.refresher_of}</p>}
      {!!L.needed_for?.length && (
        <Sec title="Why you need this in this course">
          <div className="overflow-x-auto rounded-xl border border-line"><table className="w-full border-collapse text-sm">
            <thead className="bg-ink text-left text-white"><tr><th scope="col" className="px-3 py-2">Week</th><th scope="col" className="px-3 py-2">Topic in this course</th><th scope="col" className="px-3 py-2">What you will use it for</th></tr></thead>
            <tbody>{L.needed_for.map((n) => <tr key={n.topic} className="border-t border-line align-top odd:bg-white even:bg-canvas"><td className="px-3 py-2">{n.week}</td><td className="px-3 py-2 font-semibold">{n.topic}</td><td className="px-3 py-2"><M t={n.use} /></td></tr>)}</tbody>
          </table></div>
        </Sec>
      )}
      {!!L.prerequisites?.length && <p className="mt-2 text-sm text-muted">Builds on: {L.prerequisites.join("; ")}</p>}
      {L.what && <Sec title="What it is"><p className="text-[1.05rem]"><M t={L.what} /></p></Sec>}
      {!!L.explanations?.length && (
        <Sec title="The same idea, several ways">
          <div className="space-y-2">{L.explanations.map((e) => (
            <div key={e.lens} className="grid gap-1 rounded-xl border border-line bg-white p-3 sm:grid-cols-[11rem_1fr] sm:gap-4">
              <p className="font-semibold text-teal-strong">{e.lens}</p><p><M t={e.text} /></p></div>))}</div>
        </Sec>
      )}
      {!!L.key_terms?.length && (
        <Sec title="Key terms">
          <dl className="grid gap-2 sm:grid-cols-2">{L.key_terms.map((k) => <div key={k.term} className="rounded-xl border border-line bg-white p-3"><dt className="font-semibold text-teal-strong">{k.term}</dt><dd className="mt-0.5 text-sm"><M t={k.meaning} /></dd></div>)}</dl>
        </Sec>
      )}
      {!!L.diagrams?.length && <Sec title="The idea in a picture">{L.diagrams.map((d) => <Diagram key={d.title} d={d} />)}</Sec>}
      {L.why && <Sec title="Why it matters"><M t={L.why} /></Sec>}
      {L.analogy && <Sec title="Think of it like this"><p className="rounded-xl bg-lavender p-4"><M t={L.analogy} /></p></Sec>}
      {!!L.tables?.length && <Sec title="At a glance">{L.tables.map((t) => <DataTable key={t.title} t={t} />)}</Sec>}
      {!!L.where_used?.length && <Sec title="Where it is used"><ul className="list-disc space-y-1 pl-5">{L.where_used.map((w) => <li key={w}><M t={w} /></li>)}</ul></Sec>}
      {steps.length > 0 && (
        <Sec title="Worked example" id="worked-example">
          <ol className="relative space-y-3 border-l-2 border-teal/40 pl-6">
            {steps.map((s, i) => (
              <li key={i} className="relative">
                <span aria-hidden="true" className="absolute -left-[2.15rem] top-0.5 grid h-6 w-6 place-items-center rounded-full bg-teal text-xs font-semibold text-white">{i + 1}</span>
                <p><M t={s.say} /></p>
                {(s.sql || s.calc) && <pre className="mt-2 overflow-x-auto rounded-lg bg-ink p-3 text-sm text-white"><code>{s.sql || s.calc}</code></pre>}
                {s.result && <p className="mt-1 text-sm"><b>Result:</b> <M t={s.result} /></p>}
              </li>
            ))}
          </ol>
        </Sec>
      )}
      {!!L.mistakes?.length && (
        <Sec title="Common mistakes and how to avoid them">
          <DataTable t={{ title: "", columns: ["Mistake", "Do this instead"], rows: L.mistakes.map((m) => [m.mistake, m.fix]) }} />
        </Sec>
      )}
      {L.failure_mode && !L.mistakes?.length && <Sec title="Common mistake"><p className="rounded-xl border-l-4 border-st-developing bg-st-developing/10 p-4"><M t={L.failure_mode} /></p></Sec>}
      {L.industry_task && <Sec title="Industry task"><M t={L.industry_task} /></Sec>}
      {!!L.hints?.length && <Sec title="Hints"><ol className="list-decimal pl-5">{L.hints.map((h) => <li key={h}><M t={h} /></li>)}</ol></Sec>}
      {L.independent_application && <Sec title="Try it yourself"><p className="rounded-xl border-2 border-dashed border-teal/40 p-4"><M t={L.independent_application} /></p></Sec>}
      {L.solution && <details className="mt-3 rounded-xl border border-line p-3"><summary className="cursor-pointer font-semibold">Show solution</summary><p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed"><M t={L.solution} /></p></details>}
      {!!L.recap?.length && <Sec title="Remember"><ul className="space-y-1.5">{L.recap.map((r) => <li key={r} className="flex gap-2"><span aria-hidden="true" className="text-teal">✓</span><M t={r} /></li>)}</ul></Sec>}
      {L.written_by && <p className="mt-8 text-xs text-muted">{L.written_by}.</p>}
      {!!L.source_refs?.length && <p className="mt-2 border-t border-line pt-3 text-xs text-muted">Sources: {L.source_refs.map((r) => `${r.source}${r.page ? ` p.${r.page}` : ""}`).join("; ")}</p>}
    </article>
  );
}
