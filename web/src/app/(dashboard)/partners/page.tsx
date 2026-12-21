"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, PenLine, Phone, Users } from "lucide-react";
import { cn } from "@/lib/utils";
import { AccountAvatar } from "@/components/account";
import { EmptyState } from "@/components/common";
import { InlineErrorFallback } from "@/components/error";
import { PeopleList } from "@/components/hub";
import { EVERYONE, PeopleHealth, type PeopleFilter } from "@/components/partners/people-health";
import { getChatGlances, listPartners, parseError, shouldRetryQuery } from "@/lib/api";

/**
 * PeoplePage: how things stand with everyone at a glance (the wreaths), then
 * each person and how the two of you are doing, with starting something
 * beside them. Picking a circle or a status in the wreaths narrows the list.
 * This was Home until Coming up moved there (Kris, 2026-12-21).
 *
 * Statuses, the wreaths and the chat lines stay current by themselves as
 * messages arrive: hooks/use-people-changes.ts fetches them again whenever
 * anything they rest on moved.
 */
export default function PeoplePage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const partners = data?.partners ?? [];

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

  return (
    <div className="page page-wide">
      <header>
        {/* Beside the first line of the title; the second runs under it. */}
        <AccountAvatar className="float-right -mb-2 ml-3" />
        <h1 className="font-serif text-[42px] font-bold leading-[0.95] tracking-tight md:text-5xl">
          Your relationships.
        </h1>
        <p className="mt-2 text-sm font-medium text-muted-foreground">
          How things stand with each person, from your messages and your calls. Only you see it.
        </p>
      </header>

      {isLoading && (
        <div className="mt-8 animate-pulse space-y-6" aria-busy="true">
          <div className="h-56 rounded-[24px] bg-muted" />
          <div className="h-36 rounded-card bg-muted" />
          <div className="h-36 rounded-card bg-muted" />
        </div>
      )}
      {error && !data && (
        <div className="mt-8">
          <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
        </div>
      )}
      {data && partners.length === 0 && (
        <EmptyState
          icon={<Users className="h-10 w-10" aria-hidden="true" />}
          title="Nobody here yet"
          description="Add the people who matter to you: a partner, family, friends, people you work with. Each gets a page of their own, with how things stand and what to say next."
          action={{ label: "Add someone", href: "/partners/new" }}
        />
      )}

      {/* On a laptop: everyone at a glance across the top, then your people
          on the left and starting something on the right. */}
      {partners.length > 0 && (
        <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-start lg:gap-x-10">
          <div className="min-w-0 lg:col-span-2">
            <PeopleHealth partners={partners} filter={filter} onFilter={setFilter} />
          </div>
          <div className="min-w-0">
            <PeopleList
              partners={partners}
              glances={glances}
              filter={filter}
              onFilter={setFilter}
            />
          </div>
          <div className="min-w-0 lg:sticky lg:top-10">
            <StartTalkCard />
          </div>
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
