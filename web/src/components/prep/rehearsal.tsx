"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, Lightbulb, RotateCcw, Send, Settings2, Theater } from "lucide-react";
import { parseError, rehearse } from "@/lib/api";
import type {
  RehearsalGuidance,
  RehearsalMode,
  RehearsalReply,
  RehearsalStyle,
  RehearsalTurn,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";

/**
 * Rehearsal, after the Stitch screens "Rehearsal Configuration"
 * (session_setup_identity_15) and "Simulate Rehearsal" (_10, _17): Diadi plays
 * the other person so you can practise. Always labelled as a rehearsal.
 *
 * Left out of the designs: "Hard" difficulty and "Persona logic active"
 * (there's no such engine to show), the voice recording and play buttons
 * (text only for now), and the intensity slider (three plain choices instead).
 */

const STYLES: { id: RehearsalStyle; name: string; about: string }[] = [
  { id: "guarded", name: "Guarded", about: "Short answers, slow to open up" },
  { id: "pushes_back", name: "Pushes back", about: "Disagrees and defends their side" },
  { id: "open", name: "Open", about: "Willing to listen, calm" },
  { id: "worried", name: "Worried", about: "Looks for reassurance" },
];

const MODES: { id: RehearsalMode; name: string; about: string }[] = [
  { id: "opening", name: "The opening", about: "Starting the conversation right" },
  { id: "hard_moment", name: "A hard moment", about: "Staying steady when it gets tense" },
  { id: "agreement", name: "Reaching agreement", about: "Getting to something you both accept" },
];

const GUIDANCE: { id: RehearsalGuidance; name: string; about: string }[] = [
  { id: "off", name: "Off", about: "Just the conversation." },
  { id: "light", name: "Light", about: "A short note on how each of your messages might land." },
  { id: "more", name: "More", about: "Specific notes, with words you could try." },
];

type Line = RehearsalTurn & { note?: string | null };

function Choice<T extends string>({
  label,
  options,
  value,
  onChange,
  columns,
}: {
  label: string;
  options: { id: T; name: string; about: string }[];
  value: T;
  onChange: (value: T) => void;
  columns?: boolean;
}) {
  const id = React.useId();
  return (
    <section aria-labelledby={id} className="space-y-3">
      <h2 id={id} className="font-serif text-xl font-semibold">
        {label}
      </h2>
      <div role="radiogroup" aria-labelledby={id} className={cn("grid gap-3", columns && "grid-cols-2")}>
        {options.map((option) => (
          <button
            key={option.id}
            type="button"
            role="radio"
            aria-checked={value === option.id}
            onClick={() => onChange(option.id)}
            className={cn(
              "flex min-h-16 flex-col rounded-3xl border-2 bg-card p-4 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              value === option.id ? "border-primary" : "border-transparent hover:bg-muted",
            )}
          >
            <span className="font-semibold">{option.name}</span>
            <span className="text-xs text-muted-foreground">{option.about}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

export function Rehearsal({
  talkId,
  goal,
  otherName,
  inviteToken,
  backHref,
}: {
  talkId: string;
  goal: string;
  otherName: string;
  inviteToken?: string;
  backHref: string;
}) {
  const [phase, setPhase] = React.useState<"setup" | "chat">("setup");
  const [style, setStyle] = React.useState<RehearsalStyle>("open");
  const [mode, setMode] = React.useState<RehearsalMode>("opening");
  const [guidance, setGuidance] = React.useState<RehearsalGuidance>("light");
  const [lines, setLines] = React.useState<Line[]>([]);
  const [draft, setDraft] = React.useState("");
  const [usesChat, setUsesChat] = React.useState<boolean | null>(null);
  const [problem, setProblem] = React.useState<string | null>(null);
  const endRef = React.useRef<HTMLLIElement>(null);

  const turn = useMutation({
    mutationFn: (turns: Line[]) =>
      rehearse(talkId, {
        inviteToken,
        style,
        mode,
        guidance,
        turns: turns.map(({ from, text }) => ({ from, text })),
      }),
    onSuccess: (result: RehearsalReply, turns) => {
      if (result.status !== "ready" || !result.reply) {
        setProblem(
          result.status === "no_model"
            ? "Diadi can't rehearse on this server right now."
            : "Diadi couldn't answer just now. Try again in a moment.",
        );
        return;
      }
      setProblem(null);
      setUsesChat(result.uses_chat);
      const next = [...turns];
      const last = next[next.length - 1];
      if (last && last.from === "you" && result.note) next[next.length - 1] = { ...last, note: result.note };
      setLines([...next, { from: "them", text: result.reply }]);
    },
    onError: (error) => setProblem(parseError(error).message),
  });

  React.useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [lines, turn.isPending]);

  const start = () => {
    setLines([]);
    setPhase("chat");
    turn.mutate([]);
  };

  const send = (event: React.FormEvent) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text || turn.isPending) return;
    const turns: Line[] = [...lines, { from: "you", text }];
    setLines(turns);
    setDraft("");
    turn.mutate(turns);
  };

  const styleName = STYLES.find((s) => s.id === style)?.name ?? "";
  const modeName = MODES.find((m) => m.id === mode)?.name ?? "";

  if (phase === "setup") {
    return (
      <div className="mx-auto max-w-md space-y-8 p-4 pb-24 md:p-8">
        <div>
          <Link
            href={backHref}
            className="inline-flex min-h-11 items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to getting ready
          </Link>
          <h1 className="mt-2 font-serif text-3xl font-bold">Rehearse</h1>
          <p className="mt-1 text-muted-foreground">
            Practise your talk with {otherName}: <span className="text-foreground">{goal}</span>
          </p>
          <p className="mt-3 rounded-2xl bg-muted/60 px-4 py-3 text-sm">
            Diadi plays {otherName} so you can practise. It&apos;s a rehearsal, not {otherName}: they never see
            it, and Diadi doesn&apos;t keep it.
          </p>
        </div>
        <Choice label={`Play ${otherName} as`} options={STYLES} value={style} onChange={setStyle} columns />
        <Choice label="Coaching" options={GUIDANCE} value={guidance} onChange={setGuidance} />
        <Choice label="What to practise" options={MODES} value={mode} onChange={setMode} />
        <button
          type="button"
          onClick={start}
          className="flex min-h-14 w-full items-center justify-center gap-2 rounded-full bg-primary text-lg font-semibold text-primary-foreground shadow-lg hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <Theater className="h-5 w-5" aria-hidden="true" />
          {lines.length ? "Start again" : "Start rehearsal"}
        </button>
      </div>
    );
  }

  return (
    <div className="dark flex min-h-[calc(100vh-4rem)] flex-col bg-[#1d1f21] text-white md:min-h-screen">
      <header className="flex items-center justify-between gap-3 p-4">
        <Link
          href={backHref}
          aria-label="Back to getting ready"
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-white/10 hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <div className="min-w-0 text-center">
          <h1 className="truncate font-serif text-xl font-bold">Rehearsing with {otherName}</h1>
          <p className="text-xs uppercase tracking-widest text-white/60">
            {styleName} · {modeName}
          </p>
        </div>
        <button
          type="button"
          aria-label="Rehearsal settings"
          onClick={() => setPhase("setup")}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-white/10 hover:bg-white/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70"
        >
          <Settings2 className="h-5 w-5" aria-hidden="true" />
        </button>
      </header>

      <p
        className="mx-auto mb-2 w-fit max-w-[90%] rounded-full border border-white/15 px-4 py-2 text-center text-xs text-white/75"
        data-testid="rehearsal-label"
      >
        A rehearsal: Diadi is playing {otherName}, not {otherName}
        {usesChat === null
          ? "."
          : usesChat
            ? `, from your goal, your notes and your WhatsApp chat.`
            : `, from your goal and your notes only.`}
      </p>

      <ol aria-label="Rehearsal" aria-live="polite" className="mx-auto w-full max-w-2xl flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {lines.map((line, index) => (
          <li key={index} className={cn("flex flex-col", line.from === "you" ? "items-end" : "items-start")}>
            <span className="mb-1 px-2 text-xs text-white/50">{line.from === "you" ? "You" : `Diadi as ${otherName}`}</span>
            <span
              className={cn(
                "max-w-[85%] rounded-3xl px-5 py-3 leading-relaxed",
                line.from === "you" ? "rounded-br-md bg-[#5b8770] text-white" : "rounded-bl-md bg-white/10",
              )}
            >
              {line.text}
            </span>
            {line.note && (
              <span
                className="mt-2 flex max-w-[85%] items-start gap-2 rounded-2xl bg-[#c5d3c8] px-4 py-2 text-sm text-[#16211a]"
                data-testid="coaching-note"
              >
                <Lightbulb className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                {line.note}
              </span>
            )}
          </li>
        ))}
        {turn.isPending && (
          <li className="flex items-start" aria-label={`${otherName} is answering`}>
            <span className="rounded-3xl rounded-bl-md bg-white/10 px-5 py-3 tracking-widest text-white/60">…</span>
          </li>
        )}
        <li ref={endRef} aria-hidden="true" />
      </ol>

      {problem && (
        <div role="alert" className="mx-auto mb-2 flex max-w-2xl items-center gap-3 px-4 text-sm text-amber-300">
          {problem}
          {lines.length === 0 && (
            <button type="button" onClick={start} className="inline-flex items-center gap-1 underline">
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              Try again
            </button>
          )}
        </div>
      )}

      <form onSubmit={send} className="mx-auto w-full max-w-2xl p-4">
        <div className="flex items-center gap-2 rounded-full bg-white/10 p-2 pl-5">
          <label htmlFor="rehearsal-input" className="sr-only">
            What you say
          </label>
          <input
            id="rehearsal-input"
            value={draft}
            maxLength={1000}
            autoComplete="off"
            placeholder="Type what you'd say…"
            onChange={(e) => setDraft(e.target.value)}
            className="min-h-11 flex-1 bg-transparent text-white placeholder:text-white/50 focus:outline-none"
          />
          <button
            type="submit"
            aria-label="Send"
            disabled={!draft.trim() || turn.isPending || lines.length === 0}
            className="flex h-11 w-11 items-center justify-center rounded-full bg-[#5b8770] text-white hover:bg-[#4d7560] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70 disabled:opacity-50"
          >
            <Send className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>
      </form>
    </div>
  );
}
