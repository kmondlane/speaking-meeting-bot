"use client";

import { useWizardFormData, useWizardNavigation } from "./wizard-provider";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  ArrowLeft,
  ArrowRight,
  Clock,
  EyeOff,
  Flag,
  HeartHandshake,
  Lock,
  Pencil,
  Timer,
  User,
  Users,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { PERSONA_OPTIONS } from "../persona-selector";
import { ACTIVITY_OPTIONS } from "../activity-selector";
import { VoiceSummary } from "../voice-selector";
import type { FacilitatorConfig, FacilitatorPersona } from "@/types/talk";

type ReviewSwitchKey = "anonymousMode" | "sentimentAnalysis" | "tensionAlerts" | "dialogueEquity";

const DEFAULT_SWITCHES: Record<ReviewSwitchKey, boolean> = {
  anonymousMode: false,
  sentimentAnalysis: true,
  tensionAlerts: true,
  dialogueEquity: true,
};

const LIVE_ANALYSIS: { key: ReviewSwitchKey; label: string; description: string }[] = [
  {
    key: "sentimentAnalysis",
    label: "Sentiment Analysis",
    description: "Shows the room's tone, calm to tense, during the call.",
  },
  {
    key: "tensionAlerts",
    label: "Tension Alerts",
    description: "The facilitator steps in when tension stays high.",
  },
  {
    key: "dialogueEquity",
    label: "Dialogue Equity",
    description: "A speaking timer for each of you, and a nudge when one voice dominates.",
  },
];

function SettingSwitch({
  id,
  label,
  description,
  checked,
  onChange,
}: {
  id: string;
  label: string;
  description: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <div className="flex items-start justify-between gap-4 py-2">
      <div className="min-w-0">
        <label htmlFor={id} className="text-sm font-medium text-foreground block">
          {label}
        </label>
        <p className="text-xs text-muted-foreground">{description}</p>
      </div>
      <Switch id={id} checked={checked} onCheckedChange={onChange} aria-label={label} />
    </div>
  );
}

/**
 * Step 3: Final Review
 *
 * Fourth step of the talk creation wizard where users review all
 * entered information before finalizing the talk setup. Layout follows the
 * Stitch "Final Review" design (Jan 2026): a configuration checklist, then the
 * facilitator with its description and active behaviors.
 *
 * Displays summary of:
 * - Partner name
 * - Talk goal
 * - Selected facilitator persona
 * - Duration and schedule (if set)
 *
 * Reference: Stitch export stitch_diadi_home_hub / facilitator_calibration_*
 */

// Helper to get display name for persona
function getPersonaDisplayName(persona: FacilitatorPersona): string {
  const displayNames: Record<FacilitatorPersona, string> = {
    neutral_mediator: "Neutral Mediator",
    deep_empath: "Deep Empath",
    decision_catalyst: "Decision Catalyst",
  };
  return displayNames[persona];
}

// Helper to format duration
function formatDuration(minutes: number): string {
  if (minutes < 60) {
    return `${minutes} minutes`;
  }
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  if (remainingMinutes === 0) {
    return `${hours} hour${hours > 1 ? "s" : ""}`;
  }
  return `${hours}h ${remainingMinutes}m`;
}

// Helper to format scheduled date
function formatScheduledDate(dateString?: string): string {
  if (!dateString) return "Starting now";

  const date = new Date(dateString);
  const now = new Date();
  const isToday = date.toDateString() === now.toDateString();
  const tomorrow = new Date(now);
  tomorrow.setDate(tomorrow.getDate() + 1);
  const isTomorrow = date.toDateString() === tomorrow.toDateString();

  const timeStr = date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  if (isToday) {
    return `Today at ${timeStr}`;
  }
  if (isTomorrow) {
    return `Tomorrow at ${timeStr}`;
  }

  return date.toLocaleDateString([], {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

// Stitch "Final Review" styling.
const EYEBROW = "font-sans text-xs font-bold uppercase tracking-widest text-muted-foreground";
const ITEM_CARD = "rounded-xl border border-border/70 bg-card shadow-card";

interface SummaryRowProps {
  icon: LucideIcon;
  label: string;
  value: string;
  onEdit: () => void;
  truncate?: boolean;
  className?: string;
}

/** One checklist item: an icon, the label and value, and a pencil. The whole row edits. */
function SummaryRow({ icon: Icon, label, value, onEdit, truncate = false, className }: SummaryRowProps) {
  return (
    <button
      type="button"
      onClick={onEdit}
      aria-label={`Edit ${label}: ${value}`}
      className={cn(
        "group flex w-full items-center justify-between gap-3 p-4 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:scale-[0.99]",
        className
      )}
    >
      <span className="flex min-w-0 items-center gap-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-muted text-foreground transition-colors group-hover:bg-primary/10 group-hover:text-secondary">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="min-w-0">
          <span className="mb-0.5 block text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
            {label}
          </span>
          <span
            className={cn(
              "block font-serif text-lg font-medium text-foreground",
              truncate && "line-clamp-2"
            )}
          >
            {value}
          </span>
        </span>
      </span>
      <Pencil
        className="h-4 w-4 shrink-0 text-muted-foreground/60 transition-colors group-hover:text-secondary"
        aria-hidden="true"
      />
    </button>
  );
}

const BEHAVIORS: { key: "interruptAuthority" | "directInquiry" | "silenceDetection"; label: string }[] = [
  { key: "interruptAuthority", label: "Interrupt Authority" },
  { key: "directInquiry", label: "Direct Inquiry" },
  { key: "silenceDetection", label: "Silence Detection" },
];

export function StepReview() {
  const { formData, setFieldValue } = useWizardFormData();

  const switchValue = (key: ReviewSwitchKey): boolean =>
    formData.facilitator[key] ?? DEFAULT_SWITCHES[key];

  const setSwitch = (key: ReviewSwitchKey, value: boolean) => {
    const facilitator: FacilitatorConfig = { ...formData.facilitator, [key]: value };
    setFieldValue("facilitator", facilitator);
  };
  const { nextStep, prevStep, goToStep, canGoBack } = useWizardNavigation();

  const handleContinue = () => {
    nextStep();
  };

  const handleBack = () => {
    prevStep();
  };

  const handleEditIdentity = () => {
    goToStep(0);
  };

  const handleEditGoal = () => {
    goToStep(1);
  };

  const handleEditFacilitator = () => {
    goToStep(2);
  };

  const persona = PERSONA_OPTIONS.find((p) => p.id === formData.facilitator.persona);
  const activity =
    ACTIVITY_OPTIONS.find((o) => o.id === formData.facilitator.activity) ?? ACTIVITY_OPTIONS[0]!;
  const behaviors = BEHAVIORS.filter((b) => formData.facilitator[b.key]);
  const partner = formData.partnerName || "your partner";

  return (
    <div className="flex flex-col h-full">
      {/* Step indicator */}
      <div className="mb-4">
        <span className="text-xs font-semibold uppercase tracking-wide text-secondary">
          04 / Review &amp; Confirm
        </span>
      </div>

      {/* Headline */}
      <h1 className="text-3xl md:text-4xl font-serif font-medium tracking-tight text-foreground mb-2 text-balance">
        Final Review
      </h1>
      <p className="text-sm text-muted-foreground mb-8">Review session details</p>

      <div className="flex-1 space-y-8">
        {/* Anonymous Mode, on its own card at the top */}
        <div className={cn(ITEM_CARD, "rounded-2xl p-5")}>
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <EyeOff className="h-5 w-5 shrink-0 text-foreground" aria-hidden="true" />
                <label htmlFor="anonymous-mode" className="font-serif text-lg font-bold text-foreground">
                  Anonymous Mode
                </label>
              </div>
              <p className="mt-1 pl-7 text-sm text-muted-foreground">
                The facilitator and the summary call you Person A and Person B, and your names
                aren&apos;t sent to the AI. Names you type in the goal or in files stay as written.
              </p>
            </div>
            <Switch
              id="anonymous-mode"
              checked={switchValue("anonymousMode")}
              onCheckedChange={(value) => setSwitch("anonymousMode", value)}
              aria-label="Anonymous Mode"
            />
          </div>
        </div>

        {/* Configuration checklist: one card per item */}
        <section aria-labelledby="checklist-title" className="space-y-3">
          <h2 id="checklist-title" className={cn(EYEBROW, "mb-4 pl-1")}>
            Configuration Checklist
          </h2>
          <SummaryRow
            icon={User}
            label="Partner"
            value={formData.partnerName}
            onEdit={handleEditIdentity}
            className={ITEM_CARD}
          />
          <SummaryRow
            icon={Flag}
            label="Goal"
            value={formData.goal}
            onEdit={handleEditGoal}
            truncate
            className={ITEM_CARD}
          />
          <SummaryRow
            icon={Clock}
            label="When"
            value={formatScheduledDate(formData.scheduledAt)}
            onEdit={handleEditGoal}
            className={ITEM_CARD}
          />
          <SummaryRow
            icon={Timer}
            label="Duration"
            value={formatDuration(formData.durationMinutes)}
            onEdit={handleEditGoal}
            className={ITEM_CARD}
          />

          {/* Facilitator, opened out: what it does and how it listens */}
          <div className={ITEM_CARD}>
            <SummaryRow
              icon={HeartHandshake}
              label="Facilitator"
              value={getPersonaDisplayName(formData.facilitator.persona)}
              onEdit={handleEditFacilitator}
              className="rounded-xl"
            />
            <div className="space-y-4 border-t border-border/70 px-4 pb-4 pt-3">
              {persona?.description && (
                <p className="text-sm text-muted-foreground">{persona.description}</p>
              )}
              <button
                type="button"
                onClick={handleEditFacilitator}
                aria-label={`Edit how active the facilitator is: ${activity.name}`}
                className="block w-full rounded-xl bg-muted px-4 py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                <span className="block text-sm font-medium text-foreground">{activity.name}</span>
                <span className="block text-xs text-muted-foreground">{activity.note}</span>
              </button>
              <VoiceSummary
                persona={formData.facilitator.persona}
                value={formData.facilitator.voice}
                onEdit={handleEditFacilitator}
              />
              <div className="flex flex-wrap gap-2">
                {behaviors.length > 0 ? (
                  behaviors.map((b) => (
                    <span
                      key={b.key}
                      className="inline-flex items-center rounded-full border border-secondary/30 bg-secondary/10 px-2.5 py-1 text-xs font-medium text-secondary"
                    >
                      {b.label}
                    </span>
                  ))
                ) : (
                  <span className="text-xs italic text-muted-foreground">No active behaviors enabled</span>
                )}
              </div>
              <div>
                <p className={cn(EYEBROW, "mb-1")}>Live Analysis</p>
                {LIVE_ANALYSIS.map((item) => (
                  <SettingSwitch
                    key={item.key}
                    id={`live-${item.key}`}
                    label={item.label}
                    description={item.description}
                    checked={switchValue(item.key)}
                    onChange={(value) => setSwitch(item.key, value)}
                  />
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Knowledge base: what each of you can add once the room exists */}
        <section aria-labelledby="knowledge-title" className="space-y-3">
          <h2 id="knowledge-title" className={cn(EYEBROW, "pl-1")}>
            Knowledge Base
          </h2>
          <div className="rounded-xl border border-dashed border-border bg-card p-4">
            <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Users className="h-4 w-4 text-secondary" aria-hidden="true" />
              Shared context
              <span className="text-xs font-normal text-muted-foreground">(visible to both)</span>
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              Once the room is set up, share files with {partner}, like a chat export or a voice memo.
            </p>
          </div>
          <div className="rounded-xl border border-dashed border-border bg-card p-4">
            <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Lock className="h-4 w-4 text-secondary" aria-hidden="true" />
              Private preparation
              <span className="text-xs font-normal text-muted-foreground">(only you)</span>
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              Notes and files only you see, to get ready for the call.
            </p>
          </div>
        </section>
      </div>

      {/* Navigation: the dark full-width button of the Stitch design */}
      <div className="mt-8 flex flex-col gap-3">
        <Button
          onClick={handleContinue}
          size="lg"
          className="w-full rounded-xl bg-foreground text-background shadow-lg shadow-black/10 hover:bg-black normal-case tracking-normal text-base font-medium"
        >
          Continue to Meeting Link
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
        {canGoBack && (
          <Button
            variant="outline"
            onClick={handleBack}
            className="w-full rounded-xl normal-case tracking-normal"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to Calibration
          </Button>
        )}
      </div>
    </div>
  );
}
