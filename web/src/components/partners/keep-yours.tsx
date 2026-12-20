"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Link2, Pencil, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { addPartnerNote, changePartnerNote, parseError, removePartnerNote } from "@/lib/api";
import type { NoteWords, PartnerDetail, PartnerNote } from "@/lib/api/types";
import { ICON_BUTTON } from "./keep-parts";

/** Your side of Keep in mind: the notes and links you save about someone. */

const NOTE_MAX = 500;
const URL_MAX = 2000;

export const notesKey = (partnerId: string) => ["partner-notes", partnerId];

export function Yours({ partner, notes }: { partner: PartnerDetail; notes: PartnerNote[] }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = React.useState<"note" | "link" | null>(null);
  const add = useMutation({
    mutationFn: (words: NoteWords) => addPartnerNote(partner.id, words),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: notesKey(partner.id) });
      setAdding(null);
    },
  });
  const lists = [
    { label: "Your notes", rows: notes.filter((note) => !note.url) },
    { label: "Your links", rows: notes.filter((note) => note.url) },
  ];
  return (
    <section aria-labelledby="yours-heading">
      <h3 id="yours-heading" className="text-lg font-semibold">
        Your notes and links
      </h3>
      {notes.length === 0 && !adding && (
        <p className="mt-1 max-w-[60ch] text-sm text-muted-foreground">
          Something {partner.name} mentioned, a gift idea, an article to send. Whatever you&apos;d want to
          remember next time.
        </p>
      )}
      {lists.map(
        ({ label, rows }) =>
          rows.length > 0 && (
            <ul key={label} className="mt-2 divide-y divide-border/60" aria-label={label}>
              {rows.map((note) => (
                <Row key={note.id} note={note} partner={partner} />
              ))}
            </ul>
          ),
      )}
      {adding ? (
        <NoteForm
          key={adding}
          link={adding === "link"}
          label={adding === "link" ? "Web address" : `A note about ${partner.name}`}
          pending={add.isPending}
          error={add.error}
          onSave={(note) => add.mutate(note)}
          onCancel={() => {
            add.reset();
            setAdding(null);
          }}
        />
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="min-h-11 rounded-full"
            onClick={() => setAdding("note")}
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add a note
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="min-h-11 rounded-full"
            onClick={() => setAdding("link")}
          >
            <Link2 className="h-4 w-4" aria-hidden="true" />
            Add a link
          </Button>
        </div>
      )}
    </section>
  );
}

/** The site a link opens, as the browser reads it, so a lookalike shows. */
function siteOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function Row({ note, partner }: { note: PartnerNote; partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = React.useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: notesKey(partner.id) });
  const change = useMutation({
    mutationFn: (words: NoteWords) => changePartnerNote(partner.id, note.id, words),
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
      <li className="pb-4">
        <NoteForm
          link={Boolean(note.url)}
          label={note.url ? "Web address" : `Your note about ${partner.name}`}
          start={note}
          pending={change.isPending}
          error={change.error}
          onSave={(words) => change.mutate(words)}
          onCancel={() => {
            change.reset();
            setEditing(false);
          }}
        />
      </li>
    );
  }
  const what = note.url ? "link" : "note";
  const name = note.text || (note.url ? siteOf(note.url) : "");
  return (
    <li className="py-1.5">
      <div className="flex items-start">
        {note.url ? (
          <a
            href={note.url}
            target="_blank"
            rel="noopener noreferrer"
            className="group min-w-0 flex-1 rounded-sm py-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="font-medium leading-snug underline-offset-4 [overflow-wrap:anywhere] group-hover:underline">
              {name}
              <ArrowUpRight className="ml-1 inline h-4 w-4 align-[-2px] text-muted-foreground" aria-hidden="true" />
              <span className="sr-only"> (opens in a new tab)</span>
            </span>
            {note.text && (
              <span className="block text-sm text-muted-foreground [overflow-wrap:anywhere]">{siteOf(note.url)}</span>
            )}
          </a>
        ) : (
          <p className="min-w-0 max-w-[65ch] flex-1 whitespace-pre-wrap py-2.5 leading-snug [overflow-wrap:anywhere]">
            {note.text}
          </p>
        )}
        <div className="-mr-2.5 ml-auto flex shrink-0">
          <button
            type="button"
            aria-label={`Edit ${what}: ${name}`}
            onClick={() => setEditing(true)}
            className={ICON_BUTTON}
          >
            <Pencil className="h-4 w-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={`Remove ${what}: ${name}`}
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
            className={ICON_BUTTON}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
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
  link,
  label,
  start,
  pending,
  error,
  onSave,
  onCancel,
}: {
  link: boolean;
  label: string;
  start?: PartnerNote;
  pending: boolean;
  error: Error | null;
  onSave: (words: NoteWords) => void;
  onCancel: () => void;
}) {
  const id = React.useId();
  const [text, setText] = React.useState(start?.text ?? "");
  const [url, setUrl] = React.useState(start?.url ?? "");
  const problem = error && (
    <p id={`${id}-problem`} role="alert" className="text-sm text-destructive">
      {parseError(error).message.replace(/^Value error, /, "")}
    </p>
  );
  const ready = link ? url.trim() : text.trim();
  return (
    <form
      className="mt-4 space-y-3"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !pending) onSave({ text: text.trim(), url: link ? url.trim() : null });
      }}
    >
      {link ? (
        <>
          <div className="space-y-1.5">
            <label htmlFor={id} className="text-sm font-semibold">
              {label}
            </label>
            <Input
              id={id}
              type="url"
              inputMode="url"
              autoFocus
              autoCapitalize="none"
              autoComplete="off"
              maxLength={URL_MAX}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${id}-problem` : undefined}
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              className="min-h-11 text-base md:text-base"
            />
            {problem}
          </div>
          <div className="space-y-1.5">
            <label htmlFor={`${id}-what`} className="text-sm font-semibold">
              What it is <span className="font-normal text-muted-foreground">(optional)</span>
            </label>
            <Input
              id={`${id}-what`}
              maxLength={NOTE_MAX}
              value={text}
              onChange={(event) => setText(event.target.value)}
              className="min-h-11 text-base md:text-base"
            />
          </div>
        </>
      ) : (
        <div className="space-y-1.5">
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
            aria-describedby={error ? `${id}-problem` : undefined}
            className="text-base md:text-base"
          />
          {problem}
        </div>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={pending || !ready}>
          {pending ? "Saving…" : link ? "Save link" : "Save note"}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
