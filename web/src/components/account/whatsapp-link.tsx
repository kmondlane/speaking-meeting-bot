"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, Lock, MessageCircle, RefreshCw } from "lucide-react";
import {
  fetchWhatsAppQr,
  getManageSync,
  getWhatsAppLink,
  startWhatsAppLink,
  parseError,
} from "@/lib/api";
import type { WhatsAppLink } from "@/lib/api/types";

/**
 * The account page's Integrations card for WhatsApp (docs/diadi-first-run.md,
 * step 2). This Diadi's owner links a phone here: the connect card
 * (Stitch partner_profile_david_6), the code to scan (no design: same style),
 * then the linked state (partner_profile_david_12). Anyone else sees only the
 * way to Manage sync, and only while Diadi keeps chats for them.
 */
export function WhatsAppIntegration({ signedIn = false }: { signedIn?: boolean }) {
  const { data } = useQuery({
    queryKey: ["whatsapp-link"],
    queryFn: getWhatsAppLink,
    retry: false,
    // While a phone is being linked, watch for the scan.
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state === "scan_qr" || state === "starting" ? 3000 : false;
    },
  });
  if (!data) return null;
  if (!data.can_link) return signedIn ? <KeptChats /> : null;
  if (data.state === "off") return null;

  return (
    <section id="whatsapp" aria-labelledby="integrations-heading" className="scroll-mt-24 space-y-3">
      <h2
        id="integrations-heading"
        className="text-xs font-bold uppercase tracking-widest text-muted-foreground"
      >
        Integrations
      </h2>
      <OwnerCard link={data} />
    </section>
  );
}

/** For an account that can't link: where chats they added are forgotten, or
 * words left out. */
function KeptChats() {
  const { data } = useQuery({
    queryKey: ["whatsapp-manage"],
    queryFn: getManageSync,
    retry: false,
  });
  if (!data || (data.people.length === 0 && data.words.length === 0)) return null;
  return (
    <section id="whatsapp" aria-labelledby="chats-heading" className="scroll-mt-24 space-y-1">
      <h2
        id="chats-heading"
        className="text-xs font-bold uppercase tracking-widest text-muted-foreground"
      >
        Your chats
      </h2>
      <p className="text-sm text-muted-foreground">
        Delete the chats Diadi keeps for you, or leave words out.
      </p>
      <Link
        href="/account/whatsapp"
        className="inline-flex min-h-11 items-center text-sm font-bold text-foreground underline underline-offset-4"
      >
        Manage sync
      </Link>
    </section>
  );
}

function OwnerCard({ link }: { link: WhatsAppLink }) {
  // Just linked on this page: the "linked" card (partner_profile_david_12)
  // until the person moves on. Otherwise a linked number is one row, as in
  // the Connected Services list (integration_settings).
  const [justLinked, setJustLinked] = React.useState(false);
  const previous = React.useRef(link.state);
  React.useEffect(() => {
    if (link.state === "linked" && previous.current !== "linked") setJustLinked(true);
    previous.current = link.state;
  }, [link.state]);

  if (link.state === "linked" && !justLinked) return <LinkedRow link={link} />;
  return (
    <div className="rounded-[2rem] border border-border/60 bg-card p-6 text-center shadow-[0_8px_30px_rgba(0,0,0,0.06)] sm:p-8">
      {link.state === "linked" ? (
        <Linked link={link} onDone={() => setJustLinked(false)} />
      ) : link.state === "scan_qr" ? (
        <ScanCode />
      ) : link.state === "starting" ? (
        <Starting />
      ) : link.state === "unreachable" ? (
        <Unreachable />
      ) : (
        <Connect failed={link.state === "failed"} />
      )}
    </div>
  );
}

function WhatsAppTile({ done = false }: { done?: boolean }) {
  return (
    <div className="relative mx-auto mb-6 w-fit">
      <span className="flex h-20 w-20 items-center justify-center rounded-3xl bg-[#25D366] text-white shadow-[0_10px_30px_rgba(37,211,102,0.3)]">
        <MessageCircle className="h-10 w-10" aria-hidden="true" />
      </span>
      {done && (
        <span className="absolute -bottom-2 -right-2 flex h-8 w-8 items-center justify-center rounded-full border-4 border-card bg-status-active text-white">
          <Check className="h-4 w-4" aria-hidden="true" />
        </span>
      )}
    </div>
  );
}

/** What linking gives Diadi, said plainly (the design's "Secure access"
 * box promised read-only access and nothing stored, which isn't so). */
function WhatLinkingMeans() {
  return (
    <div className="mt-8 rounded-2xl border border-border/60 bg-muted/40 p-5 text-left">
      <p className="mb-2 flex items-center justify-center gap-2 text-xs font-bold uppercase tracking-widest text-secondary">
        <Lock className="h-4 w-4" aria-hidden="true" />
        What linking means
      </p>
      <p className="text-center text-sm leading-relaxed text-muted-foreground">
        Diadi becomes a linked device on your WhatsApp, like WhatsApp Web, so it can read and send
        messages as your number. It only brings in the chats you choose, keeps them encrypted on its
        server, and only you see what it makes of them. Unlink it any time from Linked devices in
        WhatsApp.
      </p>
    </div>
  );
}

function useStart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: startWhatsAppLink,
    onSuccess: (link) => queryClient.setQueryData(["whatsapp-link"], link),
  });
}

function Connect({ failed }: { failed: boolean }) {
  const start = useStart();
  return (
    <>
      <WhatsAppTile />
      <h3 className="font-serif text-2xl font-bold sm:text-3xl">Link WhatsApp</h3>
      <p className="mx-auto mt-3 max-w-sm text-base leading-relaxed text-muted-foreground">
        Bring in the people you talk with most, with the chats you choose, so Diadi starts with
        your people instead of empty screens.
      </p>
      {failed && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          The last link didn&apos;t work. Try again.
        </p>
      )}
      <button
        type="button"
        onClick={() => start.mutate()}
        disabled={start.isPending}
        className="mt-8 flex min-h-14 w-full items-center justify-center gap-2 rounded-full bg-foreground px-6 py-4 text-lg font-bold text-background shadow-xl transition-transform hover:scale-[1.01] active:scale-[0.99] disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        {start.isPending && <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />}
        Connect phone number
      </button>
      {start.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {parseError(start.error).message}
        </p>
      )}
      <WhatLinkingMeans />
    </>
  );
}

function Starting() {
  return (
    <div className="py-6" role="status">
      <Loader2 className="mx-auto mb-4 h-8 w-8 animate-spin text-secondary" aria-hidden="true" />
      <p className="text-base text-muted-foreground">Getting a code ready…</p>
    </div>
  );
}

function ScanCode() {
  // WhatsApp changes the code about every 20 seconds.
  const { data: qr, isError } = useQuery({
    queryKey: ["whatsapp-qr"],
    queryFn: fetchWhatsAppQr,
    refetchInterval: 15_000,
    retry: false,
  });
  const [src, setSrc] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!qr) return;
    const url = URL.createObjectURL(qr);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [qr]);

  return (
    <>
      <h3 className="font-serif text-2xl font-bold sm:text-3xl">Scan with your phone</h3>
      <p className="mx-auto mt-3 max-w-sm text-base leading-relaxed text-muted-foreground">
        This page moves on by itself once WhatsApp links.
      </p>
      <div className="mx-auto mt-6 flex aspect-square w-full max-w-[264px] items-center justify-center rounded-3xl border border-border/60 bg-white p-4">
        {src ? (
          // eslint-disable-next-line @next/next/no-img-element -- a blob: URL
          <img
            src={src}
            alt="Code to scan with WhatsApp's Link a device"
            data-testid="whatsapp-qr"
            className="h-full w-full [image-rendering:pixelated]"
          />
        ) : isError ? (
          <p className="text-sm text-muted-foreground">The code isn&apos;t ready. It retries by itself.</p>
        ) : (
          <Loader2 className="h-8 w-8 animate-spin text-secondary" aria-hidden="true" />
        )}
      </div>
      <ol className="mx-auto mt-6 max-w-sm space-y-3 text-left text-sm text-foreground">
        {[
          "Open WhatsApp on your phone.",
          "Go to Settings on iPhone, or the ⋮ menu on Android, then Linked devices.",
          "Tap Link a device and point your phone at this code.",
        ].map((step, i) => (
          <li key={step} className="flex gap-3">
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-secondary">
              {i + 1}
            </span>
            <span className="leading-relaxed">{step}</span>
          </li>
        ))}
      </ol>
    </>
  );
}

function linkedNumber(link: WhatsAppLink): string {
  return link.phone_ending
    ? `number ending ${link.phone_ending}${link.name ? ` (${link.name})` : ""}`
    : "your number";
}

function Linked({ link, onDone }: { link: WhatsAppLink; onDone: () => void }) {
  return (
    <>
      <WhatsAppTile done />
      <h3 className="font-serif text-2xl font-bold sm:text-3xl">WhatsApp linked</h3>
      <p className="mx-auto mt-3 max-w-sm text-base leading-relaxed text-muted-foreground">
        Linked to the {linkedNumber(link)}.
      </p>
      <WhatLinkingMeans />
      <button
        type="button"
        onClick={onDone}
        className="mt-8 flex min-h-14 w-full items-center justify-center rounded-full bg-primary px-6 py-4 text-lg font-bold text-primary-foreground shadow-lg transition-transform hover:scale-[1.01] active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        Done
      </button>
    </>
  );
}

/** A linked number at rest: one row, like a Connected Services entry. */
function LinkedRow({ link }: { link: WhatsAppLink }) {
  return (
    <div
      role="group"
      aria-label="WhatsApp"
      className="flex items-center gap-4 rounded-[2rem] border border-border/60 bg-card p-5 shadow-[0_8px_30px_rgba(0,0,0,0.06)]"
    >
      <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-[#25D366]/15 text-[#128C4A]">
        <MessageCircle className="h-7 w-7" aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-serif text-xl font-bold">WhatsApp</span>
          <span className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-widest text-status-active">
            <span aria-hidden="true" className="h-2 w-2 rounded-full bg-status-active" />
            Active
          </span>
        </p>
        <p className="mt-0.5 text-sm text-muted-foreground">
          Linked to the {linkedNumber(link)}. Only the chats you choose come in, and only you see
          what Diadi makes of them.
        </p>
        <Link
          href="/partners/import"
          className="mt-3 inline-flex min-h-11 items-center rounded-full bg-primary/10 px-5 text-sm font-bold text-foreground transition-colors hover:bg-primary/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Bring in my people
        </Link>
        <Link
          href="/account/whatsapp"
          className="ml-2 mt-3 inline-flex min-h-11 items-center rounded-full px-4 text-sm font-bold text-primary transition-colors hover:bg-primary/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Manage sync
        </Link>
      </div>
    </div>
  );
}

function Unreachable() {
  const queryClient = useQueryClient();
  return (
    <>
      <WhatsAppTile />
      <h3 className="font-serif text-2xl font-bold">WhatsApp can&apos;t be reached</h3>
      <p className="mx-auto mt-3 max-w-sm text-base leading-relaxed text-muted-foreground">
        Diadi&apos;s WhatsApp gateway isn&apos;t answering. If it runs on your computer, check that
        it&apos;s started.
      </p>
      <button
        type="button"
        onClick={() => queryClient.invalidateQueries({ queryKey: ["whatsapp-link"] })}
        className="mx-auto mt-6 flex min-h-11 items-center gap-2 rounded-full border border-border px-5 text-sm font-semibold hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        Try again
      </button>
    </>
  );
}
