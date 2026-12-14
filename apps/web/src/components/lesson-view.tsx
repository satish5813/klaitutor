import { Badge } from "./ui";

type Step = { say: string; sql?: string; calc?: string; result?: string };
export type Lesson = {
  title?: string; what?: string; why?: string; where_used?: string[]; target?: string; prerequisites?: string[]; analogy?: string;
  worked_example?: { steps?: Step[] }; failure_mode?: string; industry_task?: string; hints?: string[]; independent_application?: string;
  solution?: string; recap?: string[]; illustrative?: boolean; source_refs?: { source: string; page: number | null; note?: string }[];
};

function Sec({ title, children, id }: { title: string; children: React.ReactNode; id?: string }) {
  return <section id={id} className="mt-5 scroll-mt-24"><h3 className="text-xs font-bold uppercase tracking-wide text-teal">{title}</h3><div className="mt-1 leading-relaxed">{children}</div></section>;
}

/** Renders a structured lesson. `showSolution` hides the solution behind a disclosure for learners. */
export function LessonView({ lesson, lang = "en" }: { lesson: Lesson; lang?: string }) {
  const L = lesson;
  return (
    <article lang={lang} className="max-w-3xl">
      <h2 className="text-2xl font-bold">{L.title}</h2>
      {L.illustrative && <p className="mt-1"><Badge tone="demo">Illustrative numbers</Badge></p>}
      {L.target && <p className="mt-3 rounded-xl bg-teal/10 p-3"><b>You will be able to:</b> {L.target}</p>}
      {!!L.prerequisites?.length && <p className="mt-2 text-sm text-muted">Builds on: {L.prerequisites.join(" · ")}</p>}
      {L.what && <Sec title="What it is">{L.what}</Sec>}
      {L.why && <Sec title="Why it matters">{L.why}</Sec>}
      {!!L.where_used?.length && <Sec title="Where it is used"><ul className="list-disc pl-5">{L.where_used.map((w) => <li key={w}>{w}</li>)}</ul></Sec>}
      {L.analogy && <Sec title="Analogy">{L.analogy}</Sec>}
      {!!L.worked_example?.steps?.length && (
        <Sec title="Worked example" id="worked-example">
          <ol className="space-y-3">
            {L.worked_example.steps.map((s, i) => (
              <li key={i} className="rounded-xl border border-line bg-white p-3">
                <p><span className="mr-2 font-mono text-xs text-muted">{i + 1}</span>{s.say}</p>
                {(s.sql || s.calc) && <pre className="mt-2 overflow-x-auto rounded-lg bg-ink p-2 text-sm text-white"><code>{s.sql || s.calc}</code></pre>}
                {s.result && <p className="mt-1 text-sm"><b>Result:</b> {s.result}</p>}
              </li>
            ))}
          </ol>
        </Sec>
      )}
      {L.failure_mode && <Sec title="Common mistake"><p className="rounded-xl border-l-4 border-st-developing bg-st-developing/10 p-3">{L.failure_mode}</p></Sec>}
      {L.industry_task && <Sec title="Industry task">{L.industry_task}</Sec>}
      {!!L.hints?.length && <Sec title="Hints"><ol className="list-decimal pl-5">{L.hints.map((h) => <li key={h}>{h}</li>)}</ol></Sec>}
      {L.independent_application && <Sec title="Try it yourself">{L.independent_application}</Sec>}
      {L.solution && <details className="mt-3 rounded-xl border border-line p-3"><summary className="cursor-pointer font-semibold">Show solution</summary><pre className="mt-2 whitespace-pre-wrap text-sm">{L.solution}</pre></details>}
      {!!L.recap?.length && <Sec title="Recap"><ul className="list-disc pl-5">{L.recap.map((r) => <li key={r}>{r}</li>)}</ul></Sec>}
      {!!L.source_refs?.length && <p className="mt-6 text-xs text-muted">Sources: {L.source_refs.map((r) => `${r.source}${r.page ? ` p.${r.page}` : ""}${r.note ? ` (${r.note})` : ""}`).join("; ")}</p>}
    </article>
  );
}
