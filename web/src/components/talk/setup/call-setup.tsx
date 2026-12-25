"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CircleCheck, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { PartnerAvatar } from "@/components/partners";
import { ParameterToggles } from "@/components/talk/parameter-toggles";
import { PartnerNameInput } from "@/components/talk/partner-name-input";
import {
  DEFAULT_RECORDING,
  RecordingChoiceFields,
  recordingChoiceText,
} from "@/components/talk/recording-choice";
import { PERSONA_OPTIONS, PersonaSelector } from "@/components/talk/persona-selector";
import {
  DEFAULT_STEP_IN,
  STEP_IN_QUESTION,
  StepInFields,
  stepInText,
} from "@/components/talk/step-in-choice";
import { currentVoice, VoicePreview, VoiceSelector } from "@/components/talk/voice-selector";
import { createTalk, getPartnerAnalysis, parseError } from "@/lib/api";
import { listPartners } from "@/lib/api/partners";
import { getRecordingOptions } from "@/lib/api/talks";
import type { PartnerSummary, StepInChoice } from "@/lib/api/types";
import { PLATFORM_NAMES, readMeetingLink } from "@/lib/call-links";
import { cn } from "@/lib/utils";
import type { CallKind, FacilitatorConfig, FacilitatorPersona } from "@/types/talk";
import { SettingRow } from "./setting-row";
import type { CallStartState } from "./use-call-start";

/**
 * The one screen between New > Call and call prep. A call can't start without
 * someone to talk to and a meeting to talk in, so those two are asked for;
 * everything else is already set and opens in place to change. After the Stitch
 * "Starting a Conversation" screen (session_setup_identity_1).
 */

const DURATIONS = [15, 30, 45, 60];
const MAX_GOAL = 200;
const MAX_CONTEXT = 500;
/** People shown to pick from; typing a name finds the rest. */
const MOST_PEOPLE = 8;
/** They both see it, so it says nothing about either of them. */
const DEFAULT_GOAL = "Talk things through together";

const DEFAULT_FACILITATOR: FacilitatorConfig = {
  kind: "disagreement",
  persona: "neutral_mediator",
  activity: "background",
  interruptAuthority: true,
  directInquiry: true,
  silenceDetection: true,
  anonymousMode: false,
  sentimentAnalysis: true,
  tensionAlerts: true,
  dialogueEquity: true,
};

/** The kinds of call, and the facilitator each one sets before you change it.
 * None makes Diadi speak more: when it steps in is up to you both. */
const CALL_KINDS: {
  id: CallKind;
  name: string;
  persona: FacilitatorPersona;
}[] = [
  { id: "catch_up", name: "Catching up", persona: "neutral_mediator" },
  { id: "decide", name: "Deciding something", persona: "decision_catalyst" },
  { id: "disagreement", name: "Working through a disagreement", persona: "neutral_mediator" },
];

const LIVE_ANALYSIS = [
  {
    key: "sentimentAnalysis",
    label: "Room tone",
    description: "Shows the room's tone, calm to tense, during the call.",
  },
  {
    key: "dialogueEquity",
    label: "Talking time",
    description:
      "A speaking timer for each of you. Diadi says something only if you both let it step in for that.",
  },
] as const;

const CARD = "rounded-[2rem] bg-card shadow-card";
const FIELD =
  "h-14 w-full rounded-full border border-border bg-background px-6 text-base shadow-none placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:h-14 md:text-base";
const AREA =
  "w-full rounded-3xl border border-border bg-background px-5 py-4 text-base placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
const LABEL = "mb-2 block font-serif text-lg font-semibold";
const CHIP = "gap-2 text-sm font-semibold normal-case tracking-normal";
// The pickers come with their own card; here they sit in the row's.
const PLAIN =
  "[&>section]:border-0 [&>section]:bg-transparent [&>section]:p-0 [&>section]:shadow-none";

type Row =
  | "goal"
  | "when"
  | "facilitator"
  | "stepIn"
  | "voice"
  | "context"
  | "name"
  | "recording"
  | "privacy";
type Errors = { partnerName?: string; meetingUrl?: string; scheduledAt?: string };

function FieldError({ id, text }: { id: string; text?: string }) {
  if (!text) return null;
  return (
    <p id={id} role="alert" className="mt-2 text-sm text-destructive">
      {text}
    </p>
  );
}

function SettingSwitch({
  label,
  description,
  checked,
  onChange,
}: {
  label: string;
  description: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  const id = React.useId();
  return (
    <div className="flex items-start justify-between gap-4 py-3">
      <div className="min-w-0">
        <label htmlFor={id} className="block font-medium">
          {label}
        </label>
        <p id={`${id}-about`} className="text-sm text-muted-foreground">
          {description}
        </p>
      </div>
      <Switch
        id={id}
        checked={checked}
        onCheckedChange={onChange}
        aria-label={label}
        aria-describedby={`${id}-about`}
      />
    </div>
  );
}

function whenText(scheduledAt: string): string {
  const at = scheduledAt ? new Date(scheduledAt) : null;
  if (!at || Number.isNaN(at.getTime())) return "When you're both ready";
  return at.toLocaleString([], {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const plain = (name?: string) => (name ?? "").trim().toLowerCase();

export function CallSetup({
  begin,
  accountName,
  persona,
}: {
  begin: CallStartState;
  /** Your account's name, if you're signed in. */
  accountName?: string;
  /** The facilitator chosen in Settings, if any. */
  persona?: FacilitatorPersona | null;
}) {
  const router = useRouter();
  const { start, from, savedGoal } = begin;

  /** A person's id, "new" for someone new, or "" to go by the name. */
  const [choice, setChoice] = React.useState(start.partnerId ?? "");
  const [partnerName, setPartnerName] = React.useState(start.partnerName ?? "");
  const [context, setContext] = React.useState(start.relationshipContext ?? "");
  const [creatorName, setCreatorName] = React.useState(start.creatorName || accountName || "");
  const [goal, setGoal] = React.useState((start.goal ?? "").slice(0, MAX_GOAL));
  const [scheduledAt, setScheduledAt] = React.useState(start.scheduledAt ?? "");
  const [duration, setDuration] = React.useState(start.durationMinutes ?? 30);
  const [facilitator, setFacilitator] = React.useState<FacilitatorConfig>({
    ...DEFAULT_FACILITATOR,
    ...(persona ? { persona } : {}),
  });
  // What you chose yourself, here or in Settings: the kind of call leaves it.
  const byHand = React.useRef({ persona: !!persona });
  // Your own answer; they give theirs when they accept.
  const [stepIn, setStepIn] = React.useState<StepInChoice[]>(DEFAULT_STEP_IN);
  const [link, setLink] = React.useState("");
  const [recording, setRecording] = React.useState(DEFAULT_RECORDING);
  // A server with no way to encrypt a transcript offers no choice.
  const options = useQuery({
    queryKey: ["recording-options"],
    queryFn: getRecordingOptions,
    retry: false,
  });
  const choosesRecording = options.data?.offered !== false;
  const [rows, setRows] = React.useState<Partial<Record<Row, boolean>>>(
    begin.later ? { when: true } : {},
  );
  const [errors, setErrors] = React.useState<Errors>({});
  const [failure, setFailure] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  const partners = useQuery({ queryKey: ["partners"], queryFn: listPartners, retry: false });
  const people = partners.data?.partners ?? [];
  // Who the call is with comes from the form, not from your people: that list
  // can still be loading, or have failed, when the call starts with someone.
  const withId = choice === "new" ? "" : choice;
  const picked = people.find((p) => p.id === withId);
  const describesPicked = !!picked && context === picked.relationship_context;
  const sameName =
    !choice && plain(partnerName)
      ? people.find((p) => plain(p.name) === plain(partnerName))
      : undefined;
  const shownPeople = people.slice(0, MOST_PEOPLE);
  if (picked && !shownPeople.includes(picked)) shownPeople.push(picked);

  // A goal is private to you until you plan a call about it, and it was
  // written about the person picked before: it must not go out on someone
  // else's invite. So it goes when you pick someone else, and comes back if
  // you pick them again.
  const goals = React.useRef(new Map<string, string>());
  const choose = (id: string) => {
    if (id === choice) return;
    if (withId) {
      goals.current.set(withId, goal);
      setGoal("");
      // Their description goes too, unless you made it your own words.
      if (describesPicked) setContext("");
    }
    const theirs = goals.current.get(id);
    if (theirs !== undefined) setGoal(theirs);
    setChoice(id);
  };
  const pick = (person: PartnerSummary) => {
    choose(person.id);
    setPartnerName(person.name);
    setErrors((was) => ({ ...was, partnerName: undefined }));
    if (!context || describesPicked) {
      setContext(person.relationship_context.slice(0, MAX_CONTEXT));
    }
  };
  // Another name is another person: the call must not stay with the one
  // picked before. A space at the end, as phone keyboards add, is not one.
  const typeName = (name: string) => {
    if (withId && name.trim() !== (picked?.name ?? partnerName).trim()) choose("");
    setPartnerName(name);
  };

  // A goal Diadi's read of your chat proposes is filled in once for each
  // person, when you haven't written one. Clearing it leaves it cleared.
  const { data: read } = useQuery({
    queryKey: ["analysis", withId],
    queryFn: () => getPartnerAnalysis(withId),
    enabled: !!withId,
    retry: false,
  });
  const suggested =
    read?.status === "ready" ? read.proposed_goal?.goal?.slice(0, MAX_GOAL) : undefined;
  const offered = React.useRef(new Set<string>());
  React.useEffect(() => {
    if (!withId || !suggested || offered.current.has(withId)) return;
    offered.current.add(withId);
    setGoal((was) => (was.trim() ? was : suggested));
  }, [withId, suggested]);
  const goalFromChat = !!suggested && goal === suggested;
  // It came from a private chat and they'll see it, so it opens to be read.
  React.useEffect(() => {
    if (goalFromChat) setRows((was) => ({ goal: true, ...was }));
  }, [goalFromChat]);

  const rowProps = (row: Row) => ({
    open: !!rows[row],
    onToggle: () => setRows((was) => ({ ...was, [row]: !was[row] })),
  });
  const change = (next: Partial<FacilitatorConfig>) =>
    setFacilitator((was) => ({ ...was, ...next }));
  const chooseKind = (kind: (typeof CALL_KINDS)[number]) =>
    change({
      kind: kind.id,
      ...(byHand.current.persona ? {} : { persona: kind.persona }),
    });

  const them = partnerName.trim();
  const meeting = readMeetingLink(link);
  const goalText = goal.trim() || DEFAULT_GOAL;
  const voice = currentVoice(facilitator.persona, facilitator.voice);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;
    setFailure(null);
    const at = scheduledAt ? new Date(scheduledAt) : null;
    const found: Errors = {};
    if (!them) found.partnerName = "Add the name of the person you'll talk with.";
    if (!link.trim()) {
      found.meetingUrl = "Add the link to your Google Meet, Zoom or Teams meeting.";
    } else if (!meeting) {
      found.meetingUrl =
        "That isn't a link to a Google Meet, Zoom or Teams meeting. Copy it from the meeting's invitation.";
    }
    if (at && !(at.getTime() > Date.now())) {
      found.scheduledAt = "That time has passed. Pick a later one, or clear it.";
    }
    setErrors(found);
    if (!meeting || Object.keys(found).length > 0) {
      if (found.scheduledAt) setRows((was) => ({ ...was, when: true }));
      const first = found.partnerName
        ? "partnerName"
        : found.meetingUrl
          ? "meeting-link"
          : "scheduledAt";
      // After the row it may be in has opened.
      requestAnimationFrame(() => document.getElementById(first)?.focus());
      return;
    }

    // Whether the call is still with the person it was started for. After
    // another name it isn't, so the request they accepted must not be used up
    // by it.
    const stillWith =
      choice !== "new" &&
      (choice && start.partnerId
        ? choice === start.partnerId
        : plain(partnerName) === plain(start.partnerName));
    const answering = stillWith ? from : undefined;

    setSaving(true);
    try {
      const made = await createTalk({
        goal: goalText,
        relationship_context: context.trim(),
        partner_name: them,
        creator_name: creatorName.trim() || undefined,
        partner_id: withId || undefined,
        new_partner: choice === "new" || undefined,
        facilitator: {
          kind: facilitator.kind,
          persona: facilitator.persona,
          // For older calls only: here what you both pick is what counts.
          activity: facilitator.activity,
          voice: facilitator.voice,
          interrupt_authority: facilitator.interruptAuthority,
          direct_inquiry: facilitator.directInquiry,
          silence_detection: facilitator.silenceDetection,
          anonymous_mode: facilitator.anonymousMode,
          sentiment_analysis: facilitator.sentimentAnalysis,
          tension_alerts: facilitator.tensionAlerts,
          dialogue_equity: facilitator.dialogueEquity,
        },
        duration_minutes: duration,
        recording,
        step_in: stepIn,
        // With its time zone: they may be in another one.
        scheduled_at: at?.toISOString(),
        platform: meeting.platform,
        meeting_url: meeting.url,
        // Skip the invite in dev mode, for testing without a partner.
        skip_consent: process.env.NODE_ENV === "development",
        from_talk_id: answering?.talkId,
        from_request_id: answering?.requestId,
        from_goal_id:
          savedGoal && savedGoal.partnerId === withId && goal.trim() ? savedGoal.id : undefined,
      });
      router.push(`/talks/${encodeURIComponent(made.id)}`);
    } catch (err) {
      setFailure(parseError(err).message);
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      noValidate
      className="grid gap-6 lg:grid-cols-2 lg:grid-rows-[auto_1fr] lg:items-start lg:gap-8"
    >
      {/* What a call can't start without */}
      <div className={cn(CARD, "min-w-0 space-y-8 p-6 md:p-8")}>
        <div>
          <label htmlFor="partnerName" className={LABEL}>
            Who are you talking with?
          </label>
          {people.length > 0 && (
            <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Your people">
              {shownPeople.map((person) => (
                <Button
                  key={person.id}
                  type="button"
                  variant={withId === person.id ? "default" : "outline"}
                  onClick={() => pick(person)}
                  aria-pressed={withId === person.id}
                  className={cn(CHIP, "max-w-full pl-2 pr-4")}
                >
                  <PartnerAvatar
                    partnerId={person.id}
                    name={person.name}
                    hasPhoto={person.has_photo}
                    className="h-7 w-7 shrink-0 bg-muted text-xs text-foreground"
                  />
                  <span className="truncate">{person.name}</span>
                </Button>
              ))}
              <Button
                type="button"
                variant={choice === "new" ? "default" : "outline"}
                onClick={() => {
                  if (withId) setPartnerName("");
                  choose("new");
                  document.getElementById("partnerName")?.focus();
                }}
                aria-pressed={choice === "new"}
                className={cn(CHIP, "px-4")}
              >
                Someone new
              </Button>
            </div>
          )}
          <PartnerNameInput
            id="partnerName"
            value={partnerName}
            // "Someone new" isn't one of your people, whatever their name.
            people={choice === "new" ? [] : people}
            onType={typeName}
            onPick={pick}
            className={cn(FIELD, errors.partnerName && "border-destructive")}
            invalid={!!errors.partnerName}
            describedBy={errors.partnerName ? "partnerName-error" : undefined}
          />
          <FieldError id="partnerName-error" text={errors.partnerName} />
          {picked && (
            <p className="mt-2 text-sm text-muted-foreground">
              {picked.talk_count > 0
                ? `This call joins your earlier calls with ${picked.name}.`
                : `This is your first call with ${picked.name}.`}
            </p>
          )}
          {sameName && (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <span>You already have a {sameName.name} in your people. Same person?</span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className={CHIP}
                onClick={() => pick(sameName)}
              >
                Same person
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className={CHIP}
                onClick={() => choose("new")}
              >
                Someone new
              </Button>
            </div>
          )}
        </div>

        <div>
          <label htmlFor="meeting-link" className={LABEL}>
            Meeting link
          </label>
          <input
            id="meeting-link"
            type="text"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            value={link}
            onChange={(event) => setLink(event.target.value)}
            placeholder="https://meet.google.com/…"
            aria-invalid={!!errors.meetingUrl}
            aria-describedby={errors.meetingUrl ? "meeting-link-error" : "meeting-link-hint"}
            className={cn(FIELD, errors.meetingUrl && "border-destructive")}
          />
          <FieldError id="meeting-link-error" text={errors.meetingUrl} />
          <div
            id="meeting-link-hint"
            className="mt-2 text-sm text-muted-foreground"
            aria-live="polite"
          >
            {meeting ? (
              <span className="flex flex-wrap items-center gap-x-4">
                <span className="inline-flex items-center gap-1.5">
                  <CircleCheck className="h-4 w-4 text-secondary" aria-hidden="true" />
                  {PLATFORM_NAMES[meeting.platform]} meeting
                </span>
                <a
                  href={meeting.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-11 items-center gap-1.5 font-medium text-foreground underline underline-offset-4"
                >
                  <ExternalLink className="h-4 w-4" aria-hidden="true" />
                  Open it to check
                </a>
              </span>
            ) : (
              "Paste a Google Meet, Zoom or Teams link. You both join there, and Diadi joins when you start the call."
            )}
          </div>
        </div>

        <div>
          <p id="call-kind-label" className={LABEL}>
            What kind of call?
          </p>
          <div
            className="flex flex-wrap gap-2"
            role="group"
            aria-labelledby="call-kind-label"
            aria-describedby="call-kind-hint"
          >
            {CALL_KINDS.map((kind) => (
              <Button
                key={kind.id}
                type="button"
                variant={facilitator.kind === kind.id ? "default" : "outline"}
                aria-pressed={facilitator.kind === kind.id}
                onClick={() => chooseKind(kind)}
                className={cn(CHIP, "h-auto min-h-11 max-w-full whitespace-normal px-4 py-2")}
              >
                {kind.name}
              </Button>
            ))}
          </div>
          <p id="call-kind-hint" className="mt-2 text-sm text-muted-foreground">
            It sets the facilitator, and the question Diadi asks if you both let it open the
            call. Diadi stays quiet unless you both let it step in.
          </p>
        </div>
      </div>

      {/* Everything else, already set */}
      <section
        aria-labelledby="already-set"
        className={cn(CARD, "min-w-0 py-3 lg:col-start-2 lg:row-span-2 lg:row-start-1")}
      >
        <h2 id="already-set" className="px-6 pb-2 pt-4 font-serif text-xl font-semibold">
          Already set, yours to change
        </h2>
        <div className="divide-y divide-border/70">
          <SettingRow label="Goal" value={goalText} {...rowProps("goal")}>
            <textarea
              id="goal"
              aria-label="Goal"
              aria-describedby="goal-hint"
              rows={3}
              maxLength={MAX_GOAL}
              value={goal}
              onChange={(event) => setGoal(event.target.value)}
              placeholder={DEFAULT_GOAL}
              className={AREA}
            />
            <p id="goal-hint" className="mt-2 text-sm text-muted-foreground">
              {goalFromChat ? (
                <span data-testid="goal-prefilled">
                  Suggested from your chat. They&apos;ll see this goal, so edit it to fit.
                </span>
              ) : (
                "They see this on the invite, and Diadi keeps the call to it."
              )}
            </p>
          </SettingRow>

          <SettingRow
            label="When"
            value={`${whenText(scheduledAt)}, ${duration} min`}
            {...rowProps("when")}
          >
            <label htmlFor="scheduledAt" className="mb-2 block text-sm font-medium">
              Day and time (optional)
            </label>
            <input
              id="scheduledAt"
              type="datetime-local"
              value={scheduledAt}
              onChange={(event) => setScheduledAt(event.target.value)}
              aria-invalid={!!errors.scheduledAt}
              aria-describedby={errors.scheduledAt ? "scheduledAt-error" : undefined}
              className={cn(
                FIELD,
                "min-w-0 appearance-none [&::-webkit-date-and-time-value]:text-left",
                errors.scheduledAt && "border-destructive",
              )}
            />
            <FieldError id="scheduledAt-error" text={errors.scheduledAt} />
            <p id="duration-label" className="mb-2 mt-5 text-sm font-medium">
              How long
            </p>
            <div
              className="grid grid-cols-2 gap-2 min-[360px]:grid-cols-4"
              role="group"
              aria-labelledby="duration-label"
            >
              {DURATIONS.map((minutes) => (
                <Button
                  key={minutes}
                  type="button"
                  variant={duration === minutes ? "default" : "outline"}
                  aria-pressed={duration === minutes}
                  onClick={() => setDuration(minutes)}
                  className={cn(CHIP, "px-1")}
                >
                  {minutes} min
                </Button>
              ))}
            </div>
          </SettingRow>

          {choosesRecording && (
            <SettingRow
              label="What's kept"
              value={recordingChoiceText(recording)}
              {...rowProps("recording")}
            >
              <RecordingChoiceFields value={recording} onChange={setRecording} />
              <p className="mt-3 text-sm text-muted-foreground">
                You both read what this means and agree before the call can start.
              </p>
            </SettingRow>
          )}

          <SettingRow
            label="Facilitator"
            value={PERSONA_OPTIONS.find((p) => p.id === facilitator.persona)?.name ?? ""}
            {...rowProps("facilitator")}
          >
            <PersonaSelector
              value={facilitator.persona}
              onChange={(next) => {
                byHand.current.persona = true;
                change({ persona: next });
              }}
            />
          </SettingRow>

          <SettingRow
            label="When Diadi may step in"
            value={stepInText(stepIn)}
            {...rowProps("stepIn")}
          >
            <p className="mb-3 text-sm font-medium">{STEP_IN_QUESTION}</p>
            <StepInFields value={stepIn} onChange={setStepIn} />
            <p className="mt-3 text-sm text-muted-foreground">
              {them || "They"} answer{them ? "s" : ""} the same question when accepting.
            </p>
          </SettingRow>

          <SettingRow
            label="Voice"
            value={voice.name}
            aside={<VoicePreview persona={facilitator.persona} value={facilitator.voice} />}
            {...rowProps("voice")}
          >
            <div className={PLAIN}>
              <VoiceSelector
                persona={facilitator.persona}
                value={facilitator.voice}
                onChange={(next) => change({ voice: next })}
              />
            </div>
          </SettingRow>

          <SettingRow
            label="About the two of you"
            value={context.trim() || "Nothing added"}
            {...rowProps("context")}
          >
            <textarea
              id="relationshipContext"
              aria-label="About the two of you"
              aria-describedby="context-hint"
              rows={3}
              maxLength={MAX_CONTEXT}
              value={context}
              onChange={(event) => setContext(event.target.value)}
              placeholder="e.g. co-founders, three years in, high trust but recent friction"
              className={AREA}
            />
            <p id="context-hint" className="mt-2 text-sm text-muted-foreground">
              {picked?.relationship_suggested && describesPicked ? (
                <span data-testid="context-prefilled">
                  Filled in from your chat with {picked.name}. Edit it to fit.
                </span>
              ) : (
                "Your bond and any history. Optional."
              )}
            </p>
          </SettingRow>

          <SettingRow
            label="Your name"
            value={creatorName.trim() || "Not added"}
            {...rowProps("name")}
          >
            <input
              id="creatorName"
              type="text"
              aria-label="Your name"
              aria-describedby="creatorName-hint"
              autoComplete="name"
              maxLength={100}
              value={creatorName}
              onChange={(event) => setCreatorName(event.target.value)}
              placeholder="How they know you"
              className={FIELD}
            />
            <p id="creatorName-hint" className="mt-2 text-sm text-muted-foreground">
              Who the invite says it&apos;s from. Without it, it says &ldquo;The other
              person&rdquo;.
            </p>
          </SettingRow>

          <SettingRow
            label="Privacy and behaviour"
            value={facilitator.anonymousMode ? "Names not used" : "Diadi uses your names"}
            {...rowProps("privacy")}
          >
            <SettingSwitch
              label="Don't use our names"
              description="The facilitator and the summary call you Person A and Person B, and your names aren't sent to the AI. Names you type in the goal or in files stay as written."
              checked={!!facilitator.anonymousMode}
              onChange={(anonymousMode) => change({ anonymousMode })}
            />
            {LIVE_ANALYSIS.map((item) => (
              <SettingSwitch
                key={item.key}
                label={item.label}
                description={item.description}
                checked={!!facilitator[item.key]}
                onChange={(value) => change({ [item.key]: value })}
              />
            ))}
            <div className="mt-3">
              <ParameterToggles
                values={facilitator}
                onChange={(key, value) => change({ [key]: value })}
              />
            </div>
          </SettingRow>
        </div>
      </section>

      <div className="min-w-0 lg:col-start-1 lg:row-start-2">
        {failure && (
          <p
            role="alert"
            className="mb-4 rounded-3xl bg-destructive/10 px-5 py-4 text-sm text-destructive"
          >
            The call wasn&apos;t set up. {failure}
          </p>
        )}
        <Button
          type="submit"
          size="lg"
          disabled={saving}
          className="h-14 w-full text-base font-semibold normal-case tracking-normal shadow-elevated"
        >
          {saving ? "Setting up…" : "Continue to call prep"}
          {!saving && <ArrowRight aria-hidden="true" />}
        </Button>
        <p className="mt-3 px-4 text-center text-sm text-muted-foreground">
          You&apos;ll get the invite link to send {them || "them"} on the next page.
        </p>
      </div>
    </form>
  );
}
