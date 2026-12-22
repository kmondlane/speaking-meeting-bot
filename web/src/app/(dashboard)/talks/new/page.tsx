"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  WizardProvider,
  useWizard,
  StepIdentity,
  StepGoal,
  StepFacilitator,
  StepReview,
  StepLaunch,
} from "@/components/talk/wizard";
import { createTalk, getTalk } from "@/lib/api/talks";
import { getPartner, listTalkRequests } from "@/lib/api/partners";
import {
  DEFAULT_FACILITATOR_CONFIG,
  type TalkWizardFormData,
} from "@/components/talk/wizard/wizard-provider";
import { listGoals } from "@/lib/api/goals";
import { getAccount } from "@/lib/api/auth";
import { getPreferences } from "@/lib/api/profile";
import { useQuery } from "@tanstack/react-query";
import { GOAL_DRAFT_KEY } from "@/components/partners/analysis";
import type { CreateTalkRequest } from "@/lib/api/types";
import type { FacilitatorVoice } from "@/types/talk";
import { Card } from "@/components/ui/card";
import { AlertCircle, CheckCircle2 } from "lucide-react";

/**
 * Session Creation Page
 *
 * Multi-step wizard for creating a new Diadi session.
 * Integrates all wizard step components and handles API submission.
 *
 * Reference: spec.md Section 6.1 POST /sessions
 */

// Progress indicator component
function WizardProgress() {
  const { currentStep, steps } = useWizard();

  return (
    <div className="hidden md:flex items-center gap-2 mb-8">
      {steps.map((step, index) => (
        <div key={step.key} className="flex items-center">
          <div
            className={`
              flex items-center justify-center w-8 h-8 rounded-full text-xs font-medium
              transition-colors duration-200
              ${
                index < currentStep
                  ? "bg-secondary text-secondary-foreground"
                  : index === currentStep
                    ? "bg-primary text-primary-foreground"
                    : "bg-muted text-muted-foreground"
              }
            `}
            aria-current={index === currentStep ? "step" : undefined}
          >
            {index < currentStep ? (
              <CheckCircle2 className="h-4 w-4" />
            ) : (
              index + 1
            )}
          </div>
          {index < steps.length - 1 && (
            <div
              className={`
                w-8 h-0.5 mx-1
                ${index < currentStep ? "bg-secondary" : "bg-muted"}
              `}
            />
          )}
        </div>
      ))}
    </div>
  );
}

// Mobile progress indicator
function MobileProgress() {
  const { currentStep, steps, currentStepConfig } = useWizard();

  return (
    <div className="md:hidden mb-6">
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs text-muted-foreground">
          Step {currentStep + 1} of {steps.length}
        </span>
        <span className="text-xs font-medium text-foreground">
          {currentStepConfig.title}
        </span>
      </div>
      <div className="h-1 bg-muted rounded-full overflow-hidden">
        <div
          className="h-full bg-secondary transition-all duration-300"
          style={{ width: `${((currentStep + 1) / steps.length) * 100}%` }}
        />
      </div>
    </div>
  );
}

// Error alert component
function ErrorAlert({ message }: { message: string }) {
  return (
    <div
      className="mb-6 p-4 rounded-lg border border-destructive/50 bg-destructive/10 flex items-start gap-3"
      role="alert"
    >
      <AlertCircle className="h-5 w-5 text-destructive shrink-0 mt-0.5" />
      <div className="flex-1">
        <p className="text-sm text-destructive font-medium">
          Failed to create call
        </p>
        <p className="text-sm text-destructive/80 mt-1">{message}</p>
      </div>
    </div>
  );
}

// Form data type for talk creation
interface TalkFormData {
  creatorName?: string;
  partnerChoice?: string;
  partnerName: string;
  relationshipContext: string;
  goal: string;
  scheduledAt?: string;
  durationMinutes: number;
  facilitator: {
    persona: "neutral_mediator" | "deep_empath" | "decision_catalyst";
    activity?: "lead" | "background";
    voice?: FacilitatorVoice;
    interruptAuthority: boolean;
    directInquiry: boolean;
    silenceDetection: boolean;
    anonymousMode?: boolean;
    sentimentAnalysis?: boolean;
    tensionAlerts?: boolean;
    dialogueEquity?: boolean;
  };
  platform: "zoom" | "meet" | "teams" | "diadi";
  meetingUrl?: string;
}

// Wrapper component that has access to wizard context
interface WizardContentWithSubmitProps {
  onCreateTalk: (formData: TalkFormData) => Promise<void>;
}

function WizardContentWithSubmit({ onCreateTalk }: WizardContentWithSubmitProps) {
  const { currentStep, formData, setSubmitting, isSubmitting, validateStep } = useWizard();
  const [error, setError] = useState<string | null>(null);

  // Handle form submission
  const handleSubmit = useCallback(async () => {
    // Validate final step
    if (!validateStep(4)) {
      return;
    }

    // Check platform URL requirement
    const requiresUrl = formData.platform !== "diadi";
    if (requiresUrl && !formData.meetingUrl) {
      setError("Meeting URL is required for external platforms");
      return;
    }

    setError(null);
    setSubmitting(true);

    try {
      await onCreateTalk(formData);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "An unexpected error occurred";
      setError(message);
      setSubmitting(false);
    }
  }, [formData, onCreateTalk, setSubmitting, validateStep]);

  // Render appropriate step
  const renderStep = () => {
    switch (currentStep) {
      case 0:
        return <StepIdentity />;
      case 1:
        return <StepGoal />;
      case 2:
        return <StepFacilitator />;
      case 3:
        return <StepReview />;
      case 4:
        return <StepLaunch onCreateTalk={handleSubmit} isSubmitting={isSubmitting} />;
      default:
        return <StepIdentity />;
    }
  };

  return (
    <>
      {error && <ErrorAlert message={error} />}
      {renderStep()}
    </>
  );
}

/** A UTC time as a datetime-local value in the reader's own time zone. */
function toLocalInput(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

/**
 * Whether the call is still with the person it was started for. After another
 * name it isn't, so the request they accepted must not be used up by it, and
 * the server must not put the call with them because of that request.
 */
function stillWith(
  start: Partial<TalkWizardFormData> | undefined,
  formData: Pick<TalkFormData, "partnerChoice" | "partnerName">
): boolean {
  if (formData.partnerChoice === "new") return false;
  if (formData.partnerChoice && start?.partnerChoice) {
    return formData.partnerChoice === start.partnerChoice;
  }
  const plain = (name?: string) => (name ?? "").trim().toLowerCase();
  return plain(formData.partnerName) === plain(start?.partnerName);
}

interface FromRequest {
  ready: boolean;
  from?: { talkId: string; requestId: string };
  /** A goal you kept, and who it is with. */
  savedGoal?: { id: string; partnerId: string };
  initialData?: Partial<TalkWizardFormData>;
  error?: string;
}

/**
 * A talk set up from an accepted request (/talks/new?from=<talk>&request=<id>)
 * starts with the partner, context, goal and chosen time filled in. One
 * started from a partner's page (/talks/new?partner=<id>) starts with that
 * person picked, and with &goal=<id> the goal you kept for them filled in.
 */
function useFromRequest(): FromRequest {
  const [state, setState] = useState<FromRequest>({ ready: false });
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const talkId = params.get("from");
    const requestId = params.get("request");
    const partnerParam = params.get("partner");
    const goalParam = params.get("goal");
    let cancelled = false;
    if (partnerParam && (!talkId || !requestId)) {
      Promise.all([
        getPartner(partnerParam),
        // Without the kept goal the wizard still opens, just without its words.
        goalParam ? listGoals().catch(() => null) : null,
      ])
        .then(([partner, list]) => {
          if (cancelled) return;
          // A goal Diadi suggested from your chat, handed over off the URL.
          let goal: string | undefined;
          try {
            const key = GOAL_DRAFT_KEY(partner.id);
            goal = window.sessionStorage.getItem(key) ?? undefined;
            window.sessionStorage.removeItem(key);
          } catch {
            goal = undefined;
          }
          const saved = list?.goals.find(
            (g) => g.stage === "saved" && g.id === goalParam && g.partner_id === partner.id
          );
          if (saved) goal = saved.goal;
          setState({
            ready: true,
            savedGoal: saved && { id: saved.id, partnerId: partner.id },
            initialData: {
              partnerChoice: partner.id,
              partnerName: partner.name,
              relationshipContext: partner.relationship_context,
              ...(goal ? { goal } : {}),
            },
          });
        })
        .catch(() => {
          if (!cancelled) setState({ ready: true, error: "Couldn't find that person." });
        });
      return () => {
        cancelled = true;
      };
    }
    if (!talkId || !requestId) {
      setState({ ready: true });
      return;
    }
    (async () => {
      try {
        const [talk, list] = await Promise.all([getTalk(talkId), listTalkRequests(talkId)]);
        const asked = list.requests.find((r) => r.id === requestId);
        if (!asked || asked.status !== "accepted") {
          throw new Error("That request isn't accepted, or already has a call.");
        }
        const creator = talk.participants.find((p) => p.role === "creator");
        const partnerId = (talk as { partner_id?: string | null }).partner_id;
        if (cancelled) return;
        setState({
          ready: true,
          from: { talkId, requestId },
          initialData: {
            // The name they already know you by, unless none was given.
            creatorName: creator?.name === "Your partner" ? undefined : creator?.name,
            partnerChoice: partnerId || undefined,
            partnerName: talk.partner_name,
            relationshipContext: talk.relationship_context,
            goal: asked.goal,
            scheduledAt: asked.chosen_time ? toLocalInput(asked.chosen_time) : undefined,
            durationMinutes: [15, 30, 45, 60].includes(talk.duration_minutes)
              ? talk.duration_minutes
              : 30,
          },
        });
      } catch (err) {
        if (!cancelled) {
          setState({
            ready: true,
            error: err instanceof Error ? err.message : "Couldn't load that request.",
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  return state;
}

// Main page component
export default function NewTalkPage() {
  const router = useRouter();
  const fromRequest = useFromRequest();
  const from = fromRequest.from;
  const savedGoal = fromRequest.savedGoal;
  // The facilitator role chosen in Settings, if any, starts picked.
  const preferences = useQuery({ queryKey: ["preferences"], queryFn: getPreferences, retry: false });
  const persona = preferences.data?.facilitator;
  // Signed in, "Your Name" starts as your account's name, unless the call
  // follows one where you gave them another.
  const account = useQuery({ queryKey: ["account"], queryFn: getAccount, retry: false });
  const creatorName = fromRequest.initialData?.creatorName || account.data?.name?.trim();
  const initialData: Partial<TalkWizardFormData> = {
    ...fromRequest.initialData,
    ...(creatorName ? { creatorName } : {}),
    ...(persona ? { facilitator: { ...DEFAULT_FACILITATOR_CONFIG, persona } } : {}),
  };
  // isFetched, not isPending: a failed request is pending again while it is
  // retried (a phone back online), and the wizard would lose what you typed.
  const ready = fromRequest.ready && preferences.isFetched && account.isFetched;

  // Handle talk creation
  const startedWith = fromRequest.initialData;
  const handleCreateTalk = useCallback(
    async (formData: TalkFormData) => {
      const answering = from && stillWith(startedWith, formData) ? from : undefined;
      // Transform wizard form data to API request format
      const request: CreateTalkRequest = {
        goal: formData.goal,
        relationship_context: formData.relationshipContext,
        partner_name: formData.partnerName,
        creator_name: formData.creatorName?.trim() || undefined,
        partner_id:
          formData.partnerChoice && formData.partnerChoice !== "new"
            ? formData.partnerChoice
            : undefined,
        new_partner: formData.partnerChoice === "new" || undefined,
        facilitator: {
          persona: formData.facilitator.persona,
          activity: formData.facilitator.activity ?? "lead",
          voice: formData.facilitator.voice,
          interrupt_authority: formData.facilitator.interruptAuthority,
          direct_inquiry: formData.facilitator.directInquiry,
          silence_detection: formData.facilitator.silenceDetection,
          anonymous_mode: formData.facilitator.anonymousMode ?? false,
          sentiment_analysis: formData.facilitator.sentimentAnalysis ?? true,
          tension_alerts: formData.facilitator.tensionAlerts ?? true,
          dialogue_equity: formData.facilitator.dialogueEquity ?? true,
        },
        duration_minutes: formData.durationMinutes,
        scheduled_at: formData.scheduledAt || undefined,
        platform: formData.platform,
        meeting_url: formData.platform !== "diadi" ? formData.meetingUrl : undefined,
        // Skip consent flow in dev mode for testing without a partner
        skip_consent: process.env.NODE_ENV === 'development',
        from_talk_id: answering?.talkId,
        from_request_id: answering?.requestId,
        from_goal_id:
          savedGoal && savedGoal.partnerId === formData.partnerChoice ? savedGoal.id : undefined,
      };

      // Create talk via API
      const response = await createTalk(request);

      // Redirect to the session detail page
      const talkId = response.id || response.talk_id;
      router.push(`/talks/${talkId}`);
    },
    [router, from, savedGoal, startedWith]
  );

  return (
    <div className="min-h-screen bg-background">
      <div className="page page-default">

        {fromRequest.error && <ErrorAlert message={fromRequest.error} />}

        {/* Wizard container */}
        {ready ? (
          <WizardProvider initialData={initialData}>
            <Card className="border-0 bg-transparent p-0 shadow-none md:border md:bg-card md:p-8 md:shadow-card">
              <WizardProgress />
              <MobileProgress />
              <WizardContentWithSubmit onCreateTalk={handleCreateTalk} />
            </Card>
          </WizardProvider>
        ) : (
          <Card className="border-0 bg-transparent p-0 shadow-none md:border md:bg-card md:p-8 md:shadow-card">
            <p className="text-sm text-muted-foreground">Loading…</p>
          </Card>
        )}
      </div>
    </div>
  );
}
