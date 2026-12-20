"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, PenLine, Phone } from "lucide-react";
import { cn } from "@/lib/utils";
import { AccountAvatar, AccountChip } from "@/components/account";
import { ActiveTalkCard, PeopleList, Welcome } from "@/components/hub";
import { InlineErrorFallback } from "@/components/error";
import { EVERYONE, PeopleHealth, type PeopleFilter } from "@/components/partners/people-health";
import { getChatGlances, listPartners, listTalks, parseError, shouldRetryQuery } from "@/lib/api";
import { getAccount } from "@/lib/api/auth";
import { transformTalk } from "@/lib/transform-talk";

/**
 * HubPage is home: how things stand with everyone at a glance (the wreaths),
 * then the people you care about and how each pair is doing; what's live,
 * starting something and a link to your calls sit beside them. Picking a
 * circle or a status in the wreaths narrows the list. A new account with
 * nobody and no talks gets the welcome instead.
 *
 * Statuses, the wreaths and the chat lines stay current by themselves as
 * messages arrive: hooks/use-people-changes.ts fetches them again whenever
 * anything they rest on moved.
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

  // What Diadi kept from each chat, in a line. New messages and a read
  // finishing are picked up by usePeopleChanges, which fetches these and the
  // statuses again together. Only a chat still being brought in is asked
  // about more often, since its import isn't a change until it is done.
  const hasChats = partners.some((partner) => partner.source !== "talk");
  const glancesQuery = useQuery({
    queryKey: ["chat-glances"],
    queryFn: getChatGlances,
    enabled: hasChats,
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.people.some((p) => p.read === null) ? 3000 : false,
  });
  const glances = React.useMemo(
    () => Object.fromEntries((glancesQuery.data?.people ?? []).map((g) => [g.partner_id, g])),
    [glancesQuery.data],
  );
  const [filter, setFilter] = React.useState<PeopleFilter>(EVERYONE);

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

      {/* On a laptop: everyone at a glance across the top, then your people
          on the left and the rest on the right. On a phone: a talk that is
          live or ready first, then everyone at a glance, then people. */}
      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:grid-rows-[auto_auto_1fr] lg:items-start lg:gap-x-10">
        {partners.length > 0 && (
          <div className="order-2 min-w-0 lg:order-none lg:col-span-2 lg:row-start-1">
            <PeopleHealth partners={partners} filter={filter} onFilter={setFilter} />
          </div>
        )}

        {primaryActiveTalk && (
          <div className="order-1 min-w-0 lg:order-none lg:col-start-2 lg:row-start-2">
            <h2 className="mb-4 font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground">
              Active Call
            </h2>
            <ActiveTalkCard talk={primaryActiveTalk} />
          </div>
        )}

        <div className="order-3 min-w-0 lg:order-none lg:col-start-1 lg:row-span-2 lg:row-start-2">
          {partners.length > 0 ? (
            <PeopleList
              partners={partners}
              glances={glances}
              filter={filter}
              onFilter={setFilter}
            />
          ) : (
            <NoPeopleYet />
          )}
        </div>

        <div
          className={cn(
            "order-4 min-w-0 space-y-6 lg:sticky lg:top-10 lg:order-none lg:col-start-2",
            primaryActiveTalk ? "lg:row-start-3" : "lg:row-span-2 lg:row-start-2",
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
        A partner, family, friends, the people you work with. Each person gets a
        page of their own: how things stand between you, what&apos;s worth
        remembering, and what to say next.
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

/**
 * HubHeader, as in the Stitch home hub: an avatar that opens your account,
 * then the page's name and a greeting. Signed out, the avatar's place goes to a
 * sign-in link instead.
 */
function HubHeader() {
  const part = useDayPart();
  const { data: account } = useQuery({ queryKey: ["account"], queryFn: getAccount });
  const signedIn = Boolean(account?.signed_in);
  const firstName =
    signedIn && account?.name ? account.name.trim().split(/\s+/)[0] : null;
  return (
    <div>
      {/* Beside the first line of the title; the second runs under it. */}
      <AccountAvatar className="float-right -mb-2 ml-3" />
      <h1 className="font-serif text-[42px] md:text-5xl font-bold leading-[0.95] tracking-tight">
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
 * The two things to start, beside your people, each under a heading that
 * says when it fits. A message is the everyday one, so it is the solid card.
 * A call is for a harder conversation: it sits apart under its own heading
 * and stays the quiet dashed card. There when wanted, not the headline. They
 * replace "Start a new talk" (2026-12-18).
 */
function StartTalkCard() {
  const heading =
    "mb-4 font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground";
  const card =
    "group flex items-center gap-4 rounded-[24px] p-5 transition-[background-color,border-color,box-shadow] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";
  const choices = [
    {
      id: "start-keeping-in-touch",
      heading: "Keeping in touch",
      href: "/write",
      icon: PenLine,
      title: "Write a message",
      text: "A reply, a thank-you, a check-in. Diadi helps with the words; you send it yourself.",
      look: "bg-card shadow-card hover:shadow-elevated",
    },
    {
      id: "start-harder-conversation",
      heading: "For a harder conversation",
      href: "/talks/new",
      icon: Phone,
      title: "Plan a call",
      text: "A disagreement, a decision for two, something you keep putting off. Diadi joins you both and keeps it fair.",
      look: "border-2 border-dashed border-border bg-transparent hover:border-primary/50 hover:bg-card",
    },
  ];
  return (
    <div className="space-y-8 lg:pt-1">
      {choices.map(({ id, heading: label, href, icon: Icon, title, text, look }) => (
        <section key={href} aria-labelledby={id}>
          <h2 id={id} className={heading}>
            {label}
          </h2>
          <Link href={href} aria-label={title} className={cn(card, look)}>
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
        </section>
      ))}
    </div>
  );
}
