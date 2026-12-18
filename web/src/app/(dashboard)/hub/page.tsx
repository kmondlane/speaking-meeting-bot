"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, PenLine, Phone } from "lucide-react";
import { cn } from "@/lib/utils";
import { AccountChip } from "@/components/account";
import { ActiveTalkCard, PeopleList, Welcome } from "@/components/hub";
import { InlineErrorFallback } from "@/components/error";
import { getChatGlances, listPartners, listTalks, parseError, shouldRetryQuery } from "@/lib/api";
import { getAccount } from "@/lib/api/auth";
import { transformTalk } from "@/lib/transform-talk";

/**
 * HubPage is home: the people you care about and how each pair is doing
 * come first; what's live, starting something and a link to your calls sit
 * beside them. A new account with nobody and no talks gets the welcome instead.
 */
export default function HubPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["talks"],
    queryFn: async () => {
      const response = await listTalks({});
      return response.talks.map(transformTalk);
    },
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });

  const partnersQuery = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const partners = partnersQuery.data?.partners ?? [];

  // What Diadi kept from each chat, in a line; asked again while any chat
  // is still being read, so a line appears when its read finishes.
  const hasChats = partners.some((partner) => partner.source !== "talk");
  const glancesQuery = useQuery({
    queryKey: ["chat-glances"],
    queryFn: getChatGlances,
    enabled: hasChats,
    retry: false,
    // Chats stay current by themselves, so the lines on home can change
    // while it is open: look again now and then.
    refetchInterval: (query) =>
      query.state.data?.people.some((p) => p.read === "reading" || p.read === null) ? 3000 : 30_000,
  });
  const glances = React.useMemo(
    () => Object.fromEntries((glancesQuery.data?.people ?? []).map((g) => [g.partner_id, g])),
    [glancesQuery.data],
  );
  // A read that just finished may have filled in a relationship too.
  const reading = glancesQuery.data?.people.filter((p) => p.read === "reading").length ?? 0;
  const queryClient = useQueryClient();
  const wasReading = React.useRef(0);
  React.useEffect(() => {
    if (reading < wasReading.current) {
      void queryClient.invalidateQueries({ queryKey: ["partners"], exact: true });
    }
    wasReading.current = reading;
  }, [reading, queryClient]);

  const talks = data || [];

  const activeTalks = talks.filter(
    (s) => s.status === "ready" || s.status === "in_progress" || s.status === "paused",
  );
  // The one that matters most: in progress, then paused, then ready.
  const primaryActiveTalk =
    activeTalks.find((s) => s.status === "in_progress") ||
    activeTalks.find((s) => s.status === "paused") ||
    activeTalks.find((s) => s.status === "ready");
  // Wait for people too, so the welcome doesn't flash for someone who has them.
  if (isLoading || partnersQuery.isLoading) {
    return (
      <div className="page page-wide" aria-busy="true">
        <div className="animate-pulse space-y-6">
          <div className="h-10 w-full max-w-md rounded-lg bg-muted" />
          <div className="h-36 rounded-card bg-muted" />
          <div className="h-36 rounded-card bg-muted" />
          <div className="h-20 rounded-card bg-muted" />
        </div>
      </div>
    );
  }

  if (error) {
    const parsedError = parseError(error);
    return (
      <div className="page page-wide">
        <HubHeader />
        <div className="mt-8">
          <InlineErrorFallback
            title="Unable to load calls"
            message={parsedError.message}
            error={error instanceof Error ? error : null}
            onRetry={parsedError.isRecoverable ? () => refetch() : undefined}
          />
        </div>
      </div>
    );
  }

  // A new account: no talks and nobody added yet. If partners couldn't
  // load, the welcome still offers every way in.
  if (talks.length === 0 && partners.length === 0) {
    return (
      <div className="page page-wide">
        <Welcome />
      </div>
    );
  }

  return (
    <div className="page page-wide">
      <HubHeader />

      {/* On a laptop: your people on the left, the rest on the right. On a
          phone: a talk that is live or ready first, then people. */}
      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:grid-rows-[auto_1fr] lg:items-start lg:gap-x-10">
        {primaryActiveTalk && (
          <div className="order-1 min-w-0 lg:order-none lg:col-start-2 lg:row-start-1">
            <h2 className="mb-4 font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground">
              Active Call
            </h2>
            <ActiveTalkCard talk={primaryActiveTalk} />
          </div>
        )}

        <div className="order-2 min-w-0 lg:order-none lg:col-start-1 lg:row-span-2 lg:row-start-1">
          {partners.length > 0 ? (
            <PeopleList partners={partners} glances={glances} />
          ) : (
            <NoPeopleYet />
          )}
        </div>

        <div
          className={cn(
            "order-3 min-w-0 space-y-6 lg:sticky lg:top-10 lg:order-none lg:col-start-2",
            primaryActiveTalk ? "lg:row-start-2" : "lg:row-span-2 lg:row-start-1",
          )}
        >
          <StartTalkCard />

          {talks.length > 0 && (
            <Link
              href="/talks"
              className="inline-flex min-h-11 items-center gap-1.5 px-1 text-sm font-semibold text-secondary hover:underline"
            >
              All your calls
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}

/** Talks but nobody listed (the list couldn't load, or every talk is archived). */
function NoPeopleYet() {
  return (
    <section className="rounded-[24px] bg-card p-6 shadow-card">
      <h2 className="font-serif text-xl font-semibold">Add the people who matter</h2>
      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
        Each person gets a page of their own: how you two are doing, what to say
        next, and the calls you have together.
      </p>
      <Link
        href="/partners/new"
        className="mt-4 inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-secondary hover:underline"
      >
        Add someone
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </section>
  );
}

/** Time of day for the greeting, read on the client so server and browser agree. */
function useDayPart(): string | null {
  const [part, setPart] = React.useState<string | null>(null);
  React.useEffect(() => {
    const hour = new Date().getHours();
    setPart(hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening");
  }, []);
  return part;
}

/** First letter of a name or email, for an avatar. */
function initialOf(text: string | null | undefined): string {
  return (text || "").trim().charAt(0).toUpperCase() || "?";
}

/**
 * HubHeader, as in the Stitch home hub: an avatar that opens your account,
 * then the page's name and a greeting. Signed out, the avatar's place goes to a
 * sign-in link instead.
 */
function HubHeader() {
  const part = useDayPart();
  const { data: account } = useQuery({ queryKey: ["account"], queryFn: getAccount });
  const signedIn = Boolean(account?.signed_in);
  const who = account?.name || account?.email || "";
  const firstName =
    signedIn && account?.name ? account.name.trim().split(/\s+/)[0] : null;
  return (
    <div>
      {signedIn && (
        <Link
          href="/account"
          aria-label={who}
          title={who}
          className="relative inline-flex h-11 w-11 items-center justify-center rounded-full border-2 border-card bg-primary/20 font-serif text-base font-semibold text-secondary shadow-sm transition-shadow hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          {initialOf(who)}
          {/* Signed in */}
          <span
            aria-hidden="true"
            className="absolute right-0 top-0 h-3 w-3 rounded-full border-2 border-background bg-primary"
          />
        </Link>
      )}
      <h1
        className={cn(
          "font-serif text-[42px] md:text-5xl font-bold leading-[0.95] tracking-tight",
          signedIn && "mt-6"
        )}
      >
        Your relationships.
      </h1>
      <p className="mt-2 min-h-5 text-sm font-medium text-muted-foreground">
        {part ? `Good ${part}${firstName ? `, ${firstName}` : ""}.` : "\u00a0"}
      </p>
      {account && !signedIn && (
        <div className="mt-2">
          <AccountChip />
        </div>
      )}
    </div>
  );
}

/**
 * The two things to start, as quiet dashed cards at the foot of the Stitch
 * "Conversations" list: a message first, since most things only need one,
 * then a call. There when wanted, not the headline. They replace "Start a
 * new talk" (2026-12-18).
 */
function StartTalkCard() {
  const choices = [
    {
      href: "/write",
      icon: PenLine,
      title: "Write a message",
      text: "Find the words with Diadi's help. You send it yourself.",
    },
    {
      href: "/talks/new",
      icon: Phone,
      title: "Plan a call",
      text: "For what's hard to say in writing. Diadi joins you both and keeps it fair.",
    },
  ];
  return (
    <div className="space-y-3">
      {choices.map(({ href, icon: Icon, title, text }) => (
        <Link
          key={href}
          href={href}
          aria-label={title}
          className="group flex items-center gap-4 rounded-[24px] border-2 border-dashed border-border bg-transparent p-5 transition-colors hover:border-primary/50 hover:bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#F4F1EB] text-primary">
            <Icon className="h-6 w-6" aria-hidden="true" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-serif text-lg font-semibold">{title}</span>
            <span className="block text-sm text-muted-foreground">{text}</span>
          </span>
          <ArrowRight
            className="h-5 w-5 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5"
            aria-hidden="true"
          />
        </Link>
      ))}
    </div>
  );
}
