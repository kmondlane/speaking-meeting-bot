"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Sprout } from "lucide-react";
import { cn } from "@/lib/utils";
import { AccountChip } from "@/components/account";
import { ActiveTalkCard, RecentTalksList, SearchBar, Welcome, YourPeople } from "@/components/hub";
import { InlineErrorFallback } from "@/components/error";
import { listPartners, listTalks, parseError, shouldRetryQuery } from "@/lib/api";
import { getAccount } from "@/lib/api/auth";
import type { Talk as ApiTalk } from "@/lib/api/types";
import type { Talk, TalkStatus } from "@/types/talk";

/**
 * Transform API talk (snake_case) to frontend talk (camelCase)
 */
function transformTalk(apiTalk: ApiTalk): Talk {
  return {
    id: apiTalk.id,
    title: apiTalk.title,
    goal: apiTalk.goal,
    relationshipContext: apiTalk.relationship_context,
    platform: apiTalk.platform as Talk["platform"],
    meetingUrl: apiTalk.meeting_url,
    durationMinutes: apiTalk.duration_minutes,
    scheduledAt: apiTalk.scheduled_at,
    status: apiTalk.status as TalkStatus,
    participants: apiTalk.participants.map((p) => ({
      id: p.id,
      name: p.name,
      role: p.role as "creator" | "invitee",
      consented: p.consented,
    })),
    facilitator: {
      persona: apiTalk.facilitator.persona as Talk["facilitator"]["persona"],
      interruptAuthority: apiTalk.facilitator.interrupt_authority,
      anonymousMode: apiTalk.facilitator.anonymous_mode ?? false,
      sentimentAnalysis: apiTalk.facilitator.sentiment_analysis ?? true,
      tensionAlerts: apiTalk.facilitator.tension_alerts ?? true,
      dialogueEquity: apiTalk.facilitator.dialogue_equity ?? true,
      directInquiry: apiTalk.facilitator.direct_inquiry,
      silenceDetection: apiTalk.facilitator.silence_detection,
    },
    createdAt: apiTalk.created_at,
    inviteToken: apiTalk.invite_token,
    botId: apiTalk.bot_id,
    clientId: apiTalk.client_id,
    viewerRole: apiTalk.viewer_role ?? undefined,
  };
}

/**
 * HubPage is the main dashboard for Diadi.
 * Displays:
 * - Search bar
 * - Active session card (if any ready/in_progress session exists)
 * - Recent sessions list
 */
export default function HubPage() {
  const [searchQuery, setSearchQuery] = React.useState("");

  // Fetch talks from API
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["talks"],
    queryFn: async () => {
      const response = await listTalks({});
      return response.talks.map(transformTalk);
    },
    // Use smart retry logic based on error type
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });

  // The people you've added, so a hub with no talks yet isn't empty.
  const partnersQuery = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    enabled: data?.length === 0,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const partners = partnersQuery.data?.partners ?? [];

  const talks = data || [];

  // Find active talks (ready, in_progress, or paused)
  const activeTalks = talks.filter(
    (s) =>
      s.status === "ready" ||
      s.status === "in_progress" ||
      s.status === "paused"
  );

  // Get the most important active talk (prioritize in_progress, then paused, then ready)
  const primaryActiveTalk = activeTalks.find(
    (s) => s.status === "in_progress"
  ) ||
    activeTalks.find((s) => s.status === "paused") ||
    activeTalks.find((s) => s.status === "ready");

  // Recent talks (excluding the primary active one)
  const recentTalks = talks.filter(
    (s) => s.id !== primaryActiveTalk?.id
  );

  // Filter talks based on search query
  const filteredRecentTalks = searchQuery
    ? recentTalks.filter(
        (s) =>
          s.goal.toLowerCase().includes(searchQuery.toLowerCase()) ||
          s.title?.toLowerCase().includes(searchQuery.toLowerCase()) ||
          s.participants.some((p) =>
            p.name.toLowerCase().includes(searchQuery.toLowerCase())
          )
      )
    : recentTalks;

  // Loading state (with no talks, wait for partners too, so the welcome
  // doesn't flash for someone who has added people)
  if (isLoading || (talks.length === 0 && partnersQuery.isLoading)) {
    return (
      <div className="page page-wide">
        <div>
          <div className="animate-pulse space-y-6">
            <div className="h-10 bg-muted rounded-lg w-full max-w-md" />
            <div className="h-48 bg-muted rounded-card" />
            <div className="space-y-3">
              <div className="h-6 bg-muted rounded w-32" />
              <div className="h-20 bg-muted rounded-card" />
              <div className="h-20 bg-muted rounded-card" />
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Error state - use parsed error for better messages
  if (error) {
    const parsedError = parseError(error);
    return (
      <div className="page page-wide">
        <div>
          <HubHeader />
          <div className="mt-8">
            <InlineErrorFallback
              title="Unable to load talks"
              message={parsedError.message}
              error={error instanceof Error ? error : null}
              onRetry={parsedError.isRecoverable ? () => refetch() : undefined}
            />
          </div>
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

  // People added, no talks yet: the start card and your people.
  if (talks.length === 0) {
    return (
      <div className="page page-wide">
        <HubHeader />
        <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-10">
          <div className="min-w-0">
            <StartSessionCard />
          </div>
          <div className="min-w-0">
            <YourPeople partners={partners} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page page-wide">
      {/* Header with title and search */}
      <HubHeader />

      {/* On a laptop: starting and the live talk on the left, your talks on the right. */}
      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-10">
        <div className="min-w-0 space-y-8">
          {/* Start a new session (Stitch home hub) */}
          <StartSessionCard />

          {/* Active talk card */}
          {primaryActiveTalk && (
            <div>
              <h2 className="mb-4 font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground">
                Active Talk
              </h2>
              <ActiveTalkCard talk={primaryActiveTalk} />
            </div>
          )}
        </div>

        <div className="min-w-0">
          {/* Desktop search bar */}
          <div className="hidden md:block">
            <SearchBar
              value={searchQuery}
              onChange={setSearchQuery}
            />
          </div>

          {/* Mobile search icon - simplified for mobile */}
          <div className="md:hidden">
            <SearchBar
              value={searchQuery}
              onChange={setSearchQuery}
              placeholder="Search..."
            />
          </div>

          {/* Recent talks. With an active talk and nothing else, there's
              nothing to list, so the "No talks yet" empty state stays hidden. */}
          {searchQuery && filteredRecentTalks.length === 0 ? (
            <p className="mt-8 text-sm text-muted-foreground" data-testid="no-search-results">
              No talks match &ldquo;{searchQuery}&rdquo;.
            </p>
          ) : (filteredRecentTalks.length > 0 || !primaryActiveTalk) && (
            <div className="mt-8">
              <RecentTalksList
                talks={filteredRecentTalks}
                limit={5}
                showViewAll={true}
              />
            </div>
          )}
        </div>
      </div>
    </div>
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
 * then "Talk." and a greeting. Signed out, the avatar's place goes to a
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
        Talk.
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
 * A small abstract picture for the start card: sage and sand shapes, in the
 * spirit of the Stitch card's artwork. Decorative only.
 */
function StartCardArt({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 120 120" aria-hidden="true" focusable="false" className={className}>
      <rect width="120" height="120" rx="6" fill="#6F8A72" />
      <path d="M58 0h62v74c-14 6-26-2-30-14-5-15-20-14-30-26C52 24 50 10 58 0Z" fill="#EDE3D1" />
      <path d="M120 120H70c-4-14 2-30 14-36 8-4 10-14 6-22 10 2 22 8 30 18v40Z" fill="#D9BFA0" />
      <path d="M0 78c16-6 30 0 36 14 4 10 12 18 22 28H0V78Z" fill="#5B7461" />
    </svg>
  );
}

/** The home hub's "Start a New Talk" card. */
function StartSessionCard() {
  return (
    <section
      aria-labelledby="start-session-title"
      className="group relative overflow-hidden rounded-[24px] bg-card shadow-card transition-shadow hover:shadow-elevated"
    >
      {/* The Stitch card's warm wash and soft glows. The art stays above the
          heading where the card is narrow: small phones and two columns. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute right-0 top-0 h-full w-2/3 bg-gradient-to-l from-[#F2EFE9] to-transparent opacity-50"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-5 -top-5 h-48 w-48 rounded-full bg-[#F0EADD] opacity-60 blur-3xl"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-2.5 right-10 h-32 w-32 rounded-full bg-primary/10 blur-2xl"
      />
      <StartCardArt className="pointer-events-none absolute right-4 top-4 h-20 w-20 opacity-90 sm:right-6 sm:top-6 sm:h-32 sm:w-32 lg:h-20 lg:w-20" />
      <div className="relative flex flex-col gap-6 p-6 md:p-8">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#F4F1EB] text-primary">
          <Sprout className="h-7 w-7" aria-hidden="true" />
        </div>
        <div className="mt-2">
          <h2 id="start-session-title" className="font-serif text-2xl font-bold">
            Start a New Talk
          </h2>
          <p className="mt-2 max-w-[70%] text-base leading-relaxed text-muted-foreground">
            Open a safe space for a new conversation.
          </p>
        </div>
        <Link
          href="/talks/new"
          className="mt-2 flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-primary py-3.5 text-base font-semibold text-primary-foreground transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:scale-[0.98] sm:w-auto sm:min-w-60 sm:self-start sm:px-10"
        >
          Begin
          <ArrowRight className="h-5 w-5" aria-hidden="true" />
        </Link>
      </div>
    </section>
  );
}
