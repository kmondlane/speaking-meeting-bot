"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Lock, Pencil, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  addPartnerNote,
  changePartnerNote,
  hideKeepInMind,
  listPartnerNotes,
  parseError,
  removePartnerNote,
} from "@/lib/api";
import type { ChatAnalysis, KeepInMindDate, PartnerDetail, PartnerNote } from "@/lib/api/types";
import { Sources, usePartnerAnalysis } from "./analysis";
import { GettingOn } from "./getting-on";
import { AddPartnerFiles, PartnerFileList, usePartnerFiles } from "./partner-files";

const NOTE_MAX = 500;
const ICON_BUTTON =
  "flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";

/** The next time a date comes: itself, or this year's or next year's day for a
 * yearly one. Null once it has passed. By the reader's own calendar. */
function nextTime({ date, yearly }: KeepInMindDate, today: Date): Date | null {
  const [year = 0, month = 1, day = 1] = date.split("-").map(Number);
  if (!yearly) {
    const when = new Date(year, month - 1, day);
    return when >= today ? when : null;
  }
  const inYear = (y: number) => {
    // 29 February is kept on the 28th in other years.
    const last = new Date(y, month, 0).getDate();
    return new Date(y, month - 1, Math.min(day, last));
  };
  const thisYear = inYear(today.getFullYear());
  return thisYear >= today ? thisYear : inYear(today.getFullYear() + 1);
}

function dayLabel(when: Date, today: Date): string {
  return when.toLocaleDateString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    ...(when.getFullYear() === today.getFullYear() ? {} : { year: "numeric" }),
  });
}

/**
 * What's worth remembering about someone: what can help you get on with them
 * (./getting-on.tsx), what they said about themselves in your chat, dates either of you mentioned there (the soonest first), each
 * opening onto the messages it comes from, and your own notes and files.
 * Nothing about health is taken from the chat (core/keep_rules.py). Nothing
 * is made up: with no chat and no notes it only offers a place to write. Only you see it, and it never goes into a call.
 */
export function KeepInMind({ partner }: { partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const analysis = usePartnerAnalysis(partner).data;
  const key = ["partner-notes", partner.id];
  const notes = useQuery({
    queryKey: key,
    queryFn: () => listPartnerNotes(partner.id),
    enabled: partner.source !== "talk",
    retry: false,
  });
  const files = usePartnerFiles(partner);
  const [adding, setAdding] = React.useState(false);
  const add = useMutation({
    mutationFn: (text: string) => addPartnerNote(partner.id, text),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: key });
      setAdding(false);
    },
  });

  // Someone known only from calls has no page of yours to write on.
  if (partner.source === "talk") return null;
  const points = analysis?.status === "ready" ? analysis.keep_in_mind : [];
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const dates = (analysis?.status === "ready" ? analysis.dates : [])
    .flatMap((point) => {
      const when = nextTime(point, today);
      return when ? [{ point, when }] : [];
    })
    .sort((a, b) => a.when.getTime() - b.when.getTime());
  const mine = notes.data?.notes ?? [];
  const kept = files.data?.files ?? [];
  const tips = analysis?.status === "ready" ? analysis.getting_on : [];
  const nothing = [mine, kept, tips, points, dates].every((list) => list.length === 0);

  return (
    <section aria-labelledby="keep-in-mind-heading" className="rounded-[2rem] bg-card p-6 shadow-sm">
      <h2
        id="keep-in-mind-heading"
        className="flex items-center gap-2 font-sans text-xs font-bold uppercase tracking-widest text-secondary"
      >
        <Bookmark className="h-4 w-4" aria-hidden="true" />
        Keep in mind
      </h2>

      {analysis?.status === "ready" && (
        <GettingOn
          partner={partner}
          analysis={analysis}
          row={(point, label) => (
            <Point
              key={point.id}
              point={point}
              words={point.text}
              label={label}
              analysis={analysis}
              partner={partner}
            />
          )}
        />
      )}

      {dates.length > 0 && analysis && (
        <div className="mt-4">
          <h3 className="text-xs font-semibold text-muted-foreground">Dates</h3>
          <ul className="divide-y divide-border/60" aria-label="Dates">
            {dates.map(({ point, when }) => (
              <Point key={point.id} point={point} words={point.title} analysis={analysis} partner={partner}>
                <span className="block text-sm text-muted-foreground" data-testid="date-when">
                  {dayLabel(when, today)}
                  {point.yearly && " · every year"}
                </span>
              </Point>
            ))}
          </ul>
        </div>
      )}

      {points.length > 0 && analysis && (
        <div className="mt-4">
          <h3 className="text-xs font-semibold text-muted-foreground">From your chat</h3>
          <ul className="divide-y divide-border/60" aria-label="From your chat">
            {points.map((point) => (
              <Point key={point.id} point={point} words={point.text} analysis={analysis} partner={partner} />
            ))}
          </ul>
        </div>
      )}

      {mine.length > 0 && (
        <div className="mt-4">
          <h3 className="text-xs font-semibold text-muted-foreground">Your notes</h3>
          <ul className="divide-y divide-border/60" aria-label="Your notes">
            {mine.map((note) => (
              <Note key={note.id} note={note} partner={partner} queryKey={key} />
            ))}
          </ul>
        </div>
      )}

      {kept.length > 0 && (
        <div className="mt-4">
          <h3 className="text-xs font-semibold text-muted-foreground">Your files</h3>
          <PartnerFileList partner={partner} files={kept} />
        </div>
      )}

      {(notes.error ?? files.error) && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {parseError(notes.error ?? files.error).message}
        </p>
      )}
      {notes.data && files.data && nothing && !adding && (
        <p className="mt-3 text-sm text-muted-foreground">
          What matters to {partner.name}, what they like, how they like things done. Anything
          you&apos;d want to remember next time, in a note, a picture, a voice memo or a PDF.
        </p>
      )}

      {adding ? (
        <NoteForm
          label={`A note about ${partner.name}`}
          pending={add.isPending}
          error={add.error}
          onSave={(text) => add.mutate(text)}
          onCancel={() => {
            add.reset();
            setAdding(false);
          }}
        />
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          {notes.data && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="min-h-11 rounded-full"
              onClick={() => setAdding(true)}
            >
              <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
              Add a note
            </Button>
          )}
          {files.data && <AddPartnerFiles partner={partner} />}
        </div>
      )}
      <p className="mt-4 flex items-start gap-1.5 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Only you see this. It&apos;s never brought into a call, and Diadi doesn&apos;t read your notes or files.
      </p>
    </section>
  );
}

/** Something from the chat, with its messages, and a way to put it away. */
function Point({
  point,
  words,
  label,
  analysis,
  partner,
  children,
}: {
  point: { id: string; cites: string[] };
  words: string;
  /** What kind of point it is, above its words. */
  label?: string;
  analysis: ChatAnalysis;
  partner: PartnerDetail;
  children?: React.ReactNode;
}) {
  const queryClient = useQueryClient();
  const hide = useMutation({
    mutationFn: () => hideKeepInMind(partner.id, point.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["analysis", partner.id] }),
  });
  return (
    <li className="py-2">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1 pt-2.5">
          {label && <p className="text-xs font-semibold text-secondary">{label}</p>}
          <p className="leading-snug [overflow-wrap:anywhere]">{words}</p>
          {children}
          <Sources point={point} analysis={analysis} name={partner.name} />
        </div>
        <button
          type="button"
          aria-label={`Don't keep: ${words}`}
          disabled={hide.isPending}
          onClick={() => hide.mutate()}
          className={ICON_BUTTON}
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {hide.error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(hide.error).message}
        </p>
      )}
    </li>
  );
}

function Note({
  note,
  partner,
  queryKey,
}: {
  note: PartnerNote;
  partner: PartnerDetail;
  queryKey: string[];
}) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = React.useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey });
  const change = useMutation({
    mutationFn: (text: string) => changePartnerNote(partner.id, note.id, text),
    onSuccess: async () => {
      await refresh();
      setEditing(false);
    },
  });
  const remove = useMutation({
    mutationFn: () => removePartnerNote(partner.id, note.id),
    onSuccess: refresh,
  });
  if (editing) {
    return (
      <li className="pb-3">
        <NoteForm
          label={`Your note about ${partner.name}`}
          start={note.text}
          pending={change.isPending}
          error={change.error}
          onSave={(text) => change.mutate(text)}
          onCancel={() => {
            change.reset();
            setEditing(false);
          }}
        />
      </li>
    );
  }
  return (
    <li className="py-2">
      <div className="flex items-start">
        <p className="min-w-0 flex-1 whitespace-pre-wrap pt-2.5 leading-snug [overflow-wrap:anywhere]">
          {note.text}
        </p>
        <button type="button" aria-label={`Edit note: ${note.text}`} onClick={() => setEditing(true)} className={ICON_BUTTON}>
          <Pencil className="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label={`Remove note: ${note.text}`}
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
          className={ICON_BUTTON}
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {remove.error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(remove.error).message}
        </p>
      )}
    </li>
  );
}

function NoteForm({
  label,
  start = "",
  pending,
  error,
  onSave,
  onCancel,
}: {
  label: string;
  start?: string;
  pending: boolean;
  error: Error | null;
  onSave: (text: string) => void;
  onCancel: () => void;
}) {
  const id = React.useId();
  const [text, setText] = React.useState(start);
  return (
    <form
      className="mt-4 space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (text.trim() && !pending) onSave(text.trim());
      }}
    >
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      <Textarea
        id={id}
        autoFocus
        rows={2}
        maxLength={NOTE_MAX}
        value={text}
        onChange={(event) => setText(event.target.value)}
        className="md:text-base"
      />
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(error).message}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={pending || !text.trim()}>
          {pending ? "Saving…" : "Save note"}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
