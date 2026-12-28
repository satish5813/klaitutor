"use client";
import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ImageIcon, MessageCircle, Mic, Send, Square, Volume2 } from "lucide-react";
import { useSpeech } from "@/components/alternatives";
import { Diagram, type DiagramT, type Lesson } from "@/components/lesson-view";
import { Button } from "@/components/ui";
import { call } from "@/lib/api";
import { SLM_DETAIL, TUTOR } from "@/lib/demo";

type Reply = { available?: boolean; ok?: boolean; hold?: boolean; reason?: string; answer?: string; worked_example?: string; check_question?: string; citations?: string[]; note?: string; verbatim?: boolean; model?: string; heard?: string; unclear?: boolean };
type Turn = { role: "user" | "bot"; text: string; extra?: string; from?: string; miss?: boolean; model?: string; verbatim?: boolean; heard?: string; english?: string; pics?: DiagramT[] };

/** The browser's own speech-to-text. Chrome and Edge have it; where it is missing the mic is hidden and typing works as before. */
type Rec = { lang: string; interimResults: boolean; continuous: boolean; onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null; onend: (() => void) | null; onerror: (() => void) | null; start(): void; stop(): void };
const recognition = () => {
  const w = window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
};
const SPOKEN = { en: ["English", "en-IN"], hi: ["हिन्दी", "hi-IN"], te: ["తెలుగు", "te-IN"] } as const;
type Lang = keyof typeof SPOKEN;

/** A chat beside the notes. The small model on this server answers from this topic's approved notes only; nothing is saved or sent to a teacher. */
/** Pictures for a topic, all from what the teacher approved: the notes' own diagrams, else the worked steps, else the main ideas of each part, as a flow. No model draws anything. */
export function pictures(lesson?: Lesson): DiagramT[] {
  if (!lesson) return [];
  if (lesson.diagrams?.length) return lesson.diagrams;
  const cut = (t: string) => (t.length > 90 ? `${t.slice(0, 90).replace(/\s+\S*$/, "")}…` : t);
  const steps = (lesson.worked_example?.steps ?? []).map((s) => s.say).filter(Boolean);
  const ideas = (lesson.sections ?? []).map((s) => s.big_idea).filter(Boolean);
  const path = steps.length >= 2 ? steps : ideas;
  return path.length >= 2 ? [{ kind: "flow", title: steps.length >= 2 ? "How it goes, step by step" : "The ideas, in order", nodes: path.slice(0, 6).map((p) => ({ label: cut(p) })) }] : [];
}
const WANTS_PICTURE = /\b(draw|diagram|picture|flow ?chart|infographic|visual|sketch|chart)\b|బొమ్మ|డయాగ్రామ్|చిత్రం|चित्र|आरेख|डायग्राम/i;

export function NotesChat({ offering, node, topic, lesson }: { offering: string; node: string; topic: string; lesson?: Lesson }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [lang, setLang] = useState<Lang>("en");
  const [listening, setListening] = useState(false);
  const canListen = useSyncExternalStore(() => () => {}, () => !!recognition(), () => false);  // known only in the browser; the server render says no
  const rec = useRef<Rec | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const voice = useSpeech("en");
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [turns, busy]);
  useEffect(() => () => { rec.current?.stop(); }, []);
  const send = async (m: string, spoken = false) => {
    const message = m.trim();
    if (message.length < 2 || busy) return;
    if (WANTS_PICTURE.test(message)) {  // a picture is drawn from the notes' own diagrams and steps, not by the model, so there is nothing to wait for
      const pics = pictures(lesson);
      setTurns((x) => [...x, { role: "user", text: message }, pics.length ? { role: "bot", text: "Here is this topic as a picture, from your notes.", pics }
        : { role: "bot", text: "These notes have no steps or diagram to draw yet. Ask a question and I will answer from the notes.", miss: false }]);
      setText(""); return;
    }
    const history = turns.filter((t) => !t.miss).slice(-6).map((t) => ({ role: t.role, text: (t.english ?? t.text).slice(0, 600) }));
    setTurns((x) => [...x, { role: "user", text: message }]); setText(""); setBusy(true);
    let r: Reply;
    try { r = await call<Reply>("POST", "/api/v1/me/chat", { offering_id: offering, node_id: node, message, history, lang }); } catch { r = { ok: false }; }
    setBusy(false);
    if (r.heard) setTurns((x) => x.map((t, i) => (i === x.length - 1 ? { ...t, english: r.heard } : t)));
    if (r.ok && spoken) voice.speak([r.answer, r.worked_example && `For example: ${r.worked_example}`].filter(Boolean).join(" "));
    setTurns((x) => [...x, r.hold ? { role: "bot", text: r.reason ?? "Chat is paused.", miss: true }
      : r.ok ? { role: "bot", text: r.answer ?? "", extra: [r.worked_example && `For example: ${r.worked_example}`, r.check_question && `Check yourself: ${r.check_question}`].filter(Boolean).join("\n"), from: [...new Set((r.citations ?? []).map((c) => c.replace(`${topic} · `, "").replace(/^Notes? · ?/, "")))].join(", "), verbatim: r.verbatim }
      : { role: "bot", text: r.unclear ? `${TUTOR} could not turn that into an English question. Please say it again, or type it.` : `${TUTOR} could not find that in these notes, so it won't guess. Try asking it another way, or send it to your teacher.`, miss: !r.unclear }]);
  };
  const listen = () => {
    const Recognition = recognition();
    if (!Recognition || busy) return;
    if (listening) { rec.current?.stop(); return; }
    voice.stop();
    const x = new Recognition();
    x.lang = SPOKEN[lang][1]; x.interimResults = true; x.continuous = false;
    let said = "";
    x.onresult = (e) => { said = Array.from(e.results).map((a) => a[0].transcript).join(" "); setText(said); };
    x.onerror = () => setListening(false);
    x.onend = () => { setListening(false); if (said.trim().length >= 2) void send(said, true); };
    rec.current = x; setListening(true); x.start();
  };
  const ideas = [`What is ${topic}?`, "Give me a simple example", "What mistakes should I avoid?", ...(pictures(lesson).length ? ["Show this topic as a picture"] : [])];
  return (
    <section aria-label="Chat about these notes" className="no-print flex h-[min(34rem,calc(100dvh-8rem))] flex-col rounded-2xl border border-line bg-surface">
      <header className="border-b border-line p-3">
        <h2 className="flex items-center gap-2 text-[15px] font-bold"><MessageCircle aria-hidden="true" size={17} className="text-teal" />Ask about this topic</h2>
        <p className="text-xs text-muted">{SLM_DETAIL ? "Answered by the SLM, a small language model on this server. Notes only. Private to you." : "Answered by the AI tutor from your notes only. Private to you."}</p>
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer font-semibold text-teal">How this works</summary>
          <ol className="mt-1 list-decimal space-y-1 pl-4 text-muted">
            <li>Your question is matched to this topic&apos;s approved notes (and what it builds on).</li>
            <li>{TUTOR} writes a short answer using only those passages, and nothing leaves this server.</li>
            <li>We check the answer is backed by the passages it cites. If not, it says so instead of guessing.</li>
            <li>Nothing is saved or marked, and it never decides what you do next. Your teacher has not checked these answers.</li>
            {canListen && <li>Voice: pick English, हिन्दी or తెలుగు and press the mic. Your browser turns your speech into text (Chrome and Edge use their own speech service for this); only that text is sent here, and no audio is kept. {TUTOR} turns Hindi or Telugu into English first, and always answers in English.</li>}
          </ol>
        </details>
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-sm" role="log" aria-live="polite">
        {turns.length === 0 && <div><p className="text-muted">Stuck on something here? Ask in your own words.</p>
          <ul className="mt-2 flex flex-wrap gap-2">{ideas.map((i) => <li key={i}><button onClick={() => void send(i)} className="min-h-9 rounded-full border border-line bg-white px-3 text-xs font-semibold hover:border-teal">{i}</button></li>)}</ul></div>}
        {turns.map((t, i) => t.role === "user"
          ? <div key={i} className="ml-8 rounded-2xl bg-ink px-3 py-2 text-white"><p lang={lang === "en" ? undefined : lang}>{t.text}</p>
              {t.english && <p className="mt-1 text-xs text-white/70">Understood as: {t.english}</p>}</div>
          : <div key={i} className={`mr-4 rounded-2xl border p-3 ${t.miss ? "border-dashed border-line text-muted" : "border-line bg-white"}`}>
              <p className="whitespace-pre-line">{t.text}</p>
              {t.extra && <p className="mt-2 whitespace-pre-line">{t.extra}</p>}
              {t.pics?.map((d) => <Diagram key={d.title} d={d} narrow />)}
              {t.from !== undefined && !t.miss && pictures(lesson).length > 0 && <button type="button" onClick={() => setTurns((x) => [...x, { role: "bot", text: "Here is this topic as a picture, from your notes.", pics: pictures(lesson) }])}
                className="mt-2 mr-3 inline-flex items-center gap-1 text-xs font-semibold text-teal underline"><ImageIcon aria-hidden="true" size={13} />Show as a picture</button>}
              {t.from !== undefined && voice.available && <button type="button" onClick={() => voice.speak([t.text, t.extra].filter(Boolean).join(" "))}
                className="mt-2 mr-3 inline-flex items-center gap-1 text-xs font-semibold text-teal underline"><Volume2 aria-hidden="true" size={13} />Listen</button>}
              {t.from !== undefined && <p className="mt-2 text-xs text-muted">{t.verbatim ? "Your notes, word for word" : `${TUTOR.replace("The ", "")} answer, not checked by a teacher`}{t.from && ` · from: ${t.from}`}</p>}
              {t.miss && <p className="mt-2 text-xs"><Link className="font-semibold text-teal underline" href={`/ask?offering=${offering}&node=${encodeURIComponent(node)}`}>Ask your teacher</Link></p>}
            </div>)}
        {busy && <p role="status" className="text-muted">Looking in your notes…</p>}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
        {canListen && <>
          <select aria-label="Language you speak" value={lang} onChange={(e) => setLang(e.target.value as Lang)} className="min-h-11 rounded-xl border border-line bg-white px-1 text-sm">
            {(Object.keys(SPOKEN) as Lang[]).map((k) => <option key={k} value={k}>{SPOKEN[k][0]}</option>)}</select>
          <Button type="button" variant={listening ? "primary" : "secondary"} aria-label={listening ? "Stop listening" : "Ask by voice"} aria-pressed={listening} disabled={busy} onClick={listen}>
            {listening ? <Square aria-hidden="true" size={16} /> : <Mic aria-hidden="true" size={16} />}</Button></>}
        <input aria-label="Your question" lang={lang === "en" ? undefined : lang} value={text} maxLength={400} onChange={(e) => setText(e.target.value)}
          placeholder={listening ? "Listening…" : "Ask a question…"} className="min-h-11 min-w-0 flex-1 rounded-xl border border-line bg-white px-3" />
        <Button type="submit" aria-label="Send" disabled={busy || text.trim().length < 2}><Send aria-hidden="true" size={16} /></Button>
      </form>
    </section>
  );
}
