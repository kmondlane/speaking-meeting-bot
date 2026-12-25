"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { AccountAvatar, AccountChip } from "@/components/account";
import { ActivityGraph } from "@/components/activity/activity-graph";
import { recentDays } from "@/components/activity/days";
import { ComingUpList, ForTodayList } from "@/components/coming-up/list";
import { InlineErrorFallback } from "@/components/error";
import { ActiveTalkCard, Welcome } from "@/components/hub";
import { StartMenu } from "@/components/navigation/start-menu";
import { OccasionBanner } from "@/components/occasions/banner";
import { RecordingDeletions } from "@/components/talk/recording-deletions";
import { getActivity, listPartners, listTalks, parseError, shouldRetryQuery } from "@/lib/api";
import { getAccount } from "@/lib/api/auth";
import { transformTalk } from "@/lib/transform-talk";
import { cn } from "@/lib/utils";

/**
 * HubPage is home: a message about today you haven't answered first, while
 * there's still time, then a call that is live or ready, then the past 90 days
 * as a small graph that opens to a day at a time, with a banner under it around
 * a holiday, then what needs you across
 * everyone, in time order. With no days to show yet, what needs you comes
 * first and the graph, saying how days get there, after it. How things stand
 * with each person is on People. A new account with nobody and no talks gets
 * the welcome instead.
 *
 * The graph and the list stay current by themselves as messages arrive
 * (hooks/use-people-changes.ts).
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

  // The same answer the graph draws (the cache is shared), to know where it goes.
  const activityQuery = useQuery({
    queryKey: ["activity"],
    queryFn: getActivity,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const { data: activity, dataUpdatedAt: activityAt } = activityQuery;
  // As of the latest answer, as the graph counts them, so the two agree.
  const hasDays = React.useMemo(
    () =>
      recentDays(activity?.days ?? [], activityAt ? new Date(activityAt) : new Date()).some(
        (day) => day.level > 0,
      ),
    [activity, activityAt],
  );
  // Until the days are in, the small graph's place is kept at the top: most
  // people coming back have days, and the rest of Home doesn't wait for them.
  const graphFirst = hasDays || activityQuery.isLoading;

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
        <RecordingDeletions className="mb-8" />
        <Welcome />
      </div>
    );
  }

  // One graph and one list, keyed, so when the first days arrive while Home is
  // open they swap places without starting over (nor the graph closing). Their
  // order on the page is their order in the page, for screen readers and Tab.
  const graph = (
    <div key="graph" className={graphFirst ? "mt-8" : undefined}>
      {/* Right across the screen, past the page's own width. */}
      <ActivityGraph small={graphFirst} />
    </div>
  );
  const holidays = (
    <div key="holidays" className="page-wide mx-auto w-full px-6 md:px-10">
      <OccasionBanner className="mt-6" />
    </div>
  );
  const list = (
    <div
      key="list"
      className={cn("page-wide mx-auto w-full px-6 pt-8 md:px-10", !graphFirst && "pb-8")}
    >
      <ComingUpList shownAbove={primaryActiveTalk?.id} />
    </div>
  );
  return (
    <>
      <div className="page page-wide pb-0 md:pb-0">
        <HubHeader />
        <RecordingDeletions className="mt-6 lg:max-w-xl" />
        <ForTodayList className="mt-8 lg:max-w-3xl" />
        {primaryActiveTalk && (
          <section aria-labelledby="active-call-title" className="mt-8 lg:max-w-xl">
            <h2
              id="active-call-title"
              className="mb-4 font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground"
            >
              Active Call
            </h2>
            <ActiveTalkCard talk={primaryActiveTalk} />
          </section>
        )}
      </div>
      {graphFirst ? [graph, holidays, list] : [list, graph, holidays]}
      <div className="page page-wide">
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
    </>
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
 * HubHeader: what this is and a greeting, with a message or a call to start and
 * an avatar that opens your account beside them. Signed out, there is a sign-in
 * link too.
 */
function HubHeader() {
  const part = useDayPart();
  const { data: account } = useQuery({ queryKey: ["account"], queryFn: getAccount });
  const signedIn = Boolean(account?.signed_in);
  const firstName =
    signedIn && account?.name ? account.name.trim().split(/\s+/)[0] : null;
  return (
    <header>
      <div className="flex items-center gap-3">
        <h1 className="mr-auto font-serif text-[42px] font-bold leading-[0.95] tracking-tight md:text-5xl">
          Home
        </h1>
        <StartMenu side="below" label="Start a message or a call" className="shrink-0" />
        <AccountAvatar />
      </div>
      <p className="mt-2 text-sm font-medium text-muted-foreground">
        <span>{part ? `Good ${part}${firstName ? `, ${firstName}` : ""}.` : "\u00a0"}</span>{" "}
        <span>What needs you, across everyone. Only you see this.</span>
      </p>
      {account && !signedIn && (
        <div className="mt-2">
          <AccountChip />
        </div>
      )}
    </header>
  );
}
