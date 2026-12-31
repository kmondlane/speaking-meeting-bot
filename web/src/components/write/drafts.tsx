"use client";

import * as React from "react";
import type { UseMutationResult } from "@tanstack/react-query";
import { PenLine, Phone, Sparkles } from "lucide-react";
import { Sources } from "@/components/partners/analysis";
import { ChangeButton, ChangeLine } from "@/components/write/change";
import { AtRisk, FAILED, NO_MODEL } from "@/components/write/notices";
import { ReplyQuote, replyTarget, type ReplyTarget } from "@/components/write/reply";
import { OUTLINE_ACTION, SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { firstNameOf } from "@/components/write/suggestions";
import { parseError } from "@/lib/api";
import type { MessageDrafts } from "@/lib/api/types";

/** More of them under those there are already, none twice. */
export function withMore<T extends MessageDrafts>(before: T, more: T): T {
  const seen = new Set(before.drafts.map((item) => item.text));
  return {
    ...before,
    drafts: [...before.drafts, ...more.drafts.filter((item) => !seen.has(item.text))],
    quotes: { ...before.quotes, ...more.quotes },
  };
}

type Offered = MessageDrafts["drafts"][number];

/** One of them, to use or to have changed first. */
function Option({
  partner,
  item,
  from,
  onUse,
  onChanged,
}: {
  partner: { id: string; name: string };
  item: Offered;
  from: MessageDrafts;
  onUse: (draft: string, replyTo: ReplyTarget | null) => void;
  onChanged?: (text: string, how: string) => void;
}) {
  const [changing, setChanging] = React.useState(false);
  const [changed, setChanged] = React.useState(false);
  const button = React.useRef<HTMLDivElement>(null);
  const id = React.useId();
  const replyTo = replyTarget(item.reply_to, from.quotes);
  return (
    <div data-testid="draft" className="rounded-2xl border border-border/60 p-4">
      {replyTo && <ReplyQuote to={replyTo} name={partner.name} className="mb-2" />}
      <p className="whitespace-pre-line font-serif text-base leading-snug [overflow-wrap:anywhere]">
        {item.text}
      </p>
      {item.why && <p className="mt-1 text-sm text-muted-foreground [overflow-wrap:anywhere]">{item.why}</p>}
      <Sources point={item} analysis={from} name={partner.name} />
      <div ref={button} className="mt-2 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => onUse(item.text, replyTo)} className={SOFT_ACTION}>
          <PenLine className="h-4 w-4" aria-hidden="true" />
          Use this
        </button>
        {onChanged && (
          <ChangeButton
            open={changing}
            controls={id}
            onClick={() => {
              setChanging((open) => !open);
              setChanged(false);
            }}
            className={OUTLINE_ACTION}
          />
        )}
        <span role="status" className="sr-only">
          {changed && "Changed. The new one is below."}
        </span>
      </div>
      {onChanged && changing && (
        <ChangeLine
          id={id}
          partnerId={partner.id}
          message={item.text}
          onChanged={(text, how) => {
            setChanging(false);
            setChanged(true);
            // The line it was asked in goes away: the keyboard stays here.
            button.current?.querySelector<HTMLElement>("[aria-controls]")?.focus({ preventScroll: true });
            onChanged(text, how);
          }}
          onClose={() => setChanging(false)}
        />
      )}
    </div>
  );
}

/** The one you had changed goes right under the one it came from. */
export function withChanged<T extends MessageDrafts>(before: T, item: Offered, text: string, how: string): T {
  if (before.drafts.some((one) => one.text === text)) return before;
  const at = before.drafts.findIndex((one) => one.text === item.text) + 1;
  const changed = { ...item, text, why: `Changed: ${how}` };
  return { ...before, drafts: [...before.drafts.slice(0, at), changed, ...before.drafts.slice(at)] };
}

/** Messages Diadi drafted from your words, under them. What you asked isn't kept. */
export function Drafts({
  partner,
  draft,
  offered,
  onMore,
  onChanged,
  keptChanges = false,
  onUse,
  onCall,
}: {
  partner: { id: string; name: string };
  draft: Pick<UseMutationResult<MessageDrafts, Error, unknown>, "data" | "isError" | "error" | "isPending">;
  /** All there is to choose from, with those asked for since; without it, the latest answer. */
  offered?: MessageDrafts | null;
  /** Asks for others. Left out when what is in the box is no longer what they were for. */
  onMore?: () => void;
  /** One of them, changed the way you asked. Left out where that isn't offered. */
  onChanged?: (item: Offered, text: string, how: string) => void;
  /** The one you use is kept beside what you make of it (components/write/changes.tsx). */
  keptChanges?: boolean;
  onUse: (draft: string, replyTo: ReplyTarget | null) => void;
  onCall: (goal?: string | null) => void;
}) {
  const first = firstNameOf(partner.name);
  const latest = draft.data;
  const result = offered === undefined ? latest : offered;
  const count = offered?.drafts.length ?? 0;
  // The first of those asked for since comes into view, wherever it was asked.
  const list = React.useRef<HTMLDivElement>(null);
  const before = React.useRef<string[]>([]);
  React.useEffect(() => {
    const seen = before.current;
    before.current = offered?.drafts.map((item) => item.text) ?? [];
    const from = before.current.findIndex((text) => !seen.includes(text));
    if (seen.length === 0 || from < 0 || count <= seen.length) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.current
      ?.querySelectorAll("[data-testid=draft]")
      [from]?.scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" });
  }, [count, offered]);
  const noneNew =
    Boolean(offered) && !draft.isPending && latest?.status === "ready" && latest !== offered && latest.drafts.length === 0;
  return (
    <>
      {latest?.status === "help" && <AtRisk />}
      {result?.status === "ready" && (
        <div ref={list} className="mt-4 space-y-3" data-testid="drafts">
          {result.live && (
            <div className="rounded-2xl bg-muted/60 px-4 py-3 text-sm">
              <p className="font-semibold">This one goes better out loud.</p>
              <p className="mt-0.5">{result.live.reason}</p>
              <button
                type="button"
                onClick={() => onCall(result.live?.goal)}
                className={TEXT_ACTION}
              >
                <Phone className="h-4 w-4" aria-hidden="true" />
                Plan a call with {first}
              </button>
            </div>
          )}
          {result.missing && (
            <div className="rounded-2xl bg-muted/60 px-4 py-3 text-sm" data-testid="draft-missing">
              {!result.unsure && (
                <p className="mb-1">
                  {result.uses_chat
                    ? `Diadi didn't find enough in your chat with ${first} to make this personal.`
                    : `Diadi has no chat with ${first} to go on, so it can't make this personal yet.`}
                </p>
              )}
              <p className="font-semibold">{result.missing}</p>
              <p className="mt-1 text-muted-foreground">Add it to your message above and ask again.</p>
            </div>
          )}
          {result.drafts.length === 0 && !result.live && !result.missing && (
            <p className="text-sm text-muted-foreground">
              {result.as_it_is
                ? "Diadi would send yours as it is."
                : "Diadi had nothing to suggest for that. Try saying a little more."}
            </p>
          )}
          {result.drafts.map((item) => (
            <Option
              key={item.text}
              partner={partner}
              item={item}
              from={result}
              onUse={onUse}
              onChanged={onChanged && ((text, how) => onChanged(item, text, how))}
            />
          ))}
          {onMore && result.drafts.length > 0 && (
            <button type="button" onClick={onMore} disabled={draft.isPending} className={SOFT_ACTION}>
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              {draft.isPending ? "Finding more…" : "More options"}
            </button>
          )}
          {noneNew && (
            <p role="status" className="text-sm text-muted-foreground">
              Diadi has no others for this one.
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            {keptChanges
              ? "What you ask isn't kept. A message you use is, beside what you change in it, until you delete it."
              : "Nothing you asked here is kept."}
          </p>
        </div>
      )}
      {draft.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {parseError(draft.error).message}
        </p>
      )}
      {latest && (latest.status === "no_model" || latest.status === "failed") && (
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          {latest.status === "no_model" ? NO_MODEL : FAILED}
        </p>
      )}
    </>
  );
}
