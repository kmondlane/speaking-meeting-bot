"use client";

import { useQuery } from "@tanstack/react-query";
import { listPartners } from "@/lib/api/partners";
import type { PartnerSummary } from "@/lib/api/types";
import { useWizardFormData, useWizardNavigation } from "./wizard-provider";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { ArrowRight } from "lucide-react";
import { cn } from "@/lib/utils";

// Stitch "Session Setup" styling, shared by this step's parts.
const PANEL = "rounded-2xl border border-border/70 bg-background/60 p-5";
const EYEBROW = "text-[11px] font-bold uppercase tracking-widest text-muted-foreground";
const FIELD =
  "h-12 md:h-12 rounded-xl border-transparent bg-card font-serif text-lg md:text-lg shadow-none placeholder:font-serif placeholder:text-muted-foreground/70";
const CHIP = "rounded-full normal-case tracking-normal text-xs font-semibold";

/** The pair, as the Stitch "The Dyad" card: two initials and both names. */
function Dyad({ you, partner }: { you: string; partner: string }) {
  const initial = (name: string) => name.trim().charAt(0).toUpperCase();
  return (
    <div className={cn(PANEL, "flex flex-col items-center gap-3 text-center")}>
      <p className={cn(EYEBROW, "self-start")}>The Dyad</p>
      <div className="flex -space-x-2" aria-hidden="true">
        <span className="flex h-12 w-12 items-center justify-center rounded-full bg-[#EDE5D8] font-serif text-lg font-semibold ring-2 ring-card">
          {initial(you) || "?"}
        </span>
        <span className="flex h-12 w-12 items-center justify-center rounded-full bg-primary/20 font-serif text-lg font-semibold text-secondary ring-2 ring-card">
          {initial(partner) || "?"}
        </span>
      </div>
      <p className="font-serif text-xl">
        {you.trim() || "You"} &amp; {partner.trim() || "your partner"}
      </p>
    </div>
  );
}

/**
 * Step 0: Identity & Bond
 *
 * First step of the session creation wizard where users identify:
 * - Partner's name
 * - Relationship context
 *
 * Reference: requirements.md Section 6.4 Step 0
 */
export function StepIdentity() {
  const { formData, setFieldValue, getFieldError } =
    useWizardFormData();
  const { nextStep } = useWizardNavigation();

  const partnerNameError = getFieldError("partnerName");
  // People you've talked with before, so a new talk joins the right pair
  // instead of being matched by a typed name.
  const { data: partnerList } = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    retry: false,
  });
  const pastPartners: PartnerSummary[] = partnerList?.partners ?? [];
  const picked = pastPartners.find((p) => p.id === formData.partnerChoice);
  const typed = formData.partnerName.trim().toLowerCase();
  const sameName =
    !formData.partnerChoice && typed
      ? pastPartners.find((p) => p.name.trim().toLowerCase() === typed)
      : undefined;

  // A goal is private to you until you plan a call about it, and it was
  // written about the person picked before: it must not go out on someone
  // else's invite. So it goes when you pick someone else.
  const choose = (id: string) => {
    if (picked && picked.id !== id) setFieldValue("goal", "");
    setFieldValue("partnerChoice", id);
  };

  const pickPartner = (partner: PartnerSummary) => {
    choose(partner.id);
    setFieldValue("partnerName", partner.name);
    if (!formData.relationshipContext) {
      setFieldValue("relationshipContext", partner.relationship_context);
    }
  };
  const relationshipContextError = getFieldError("relationshipContext");

  const handleContinue = () => {
    nextStep();
  };

  return (
    <div className="flex flex-col h-full">
      {/* Step indicator */}
      <div className="mb-4">
        <span className="text-xs font-semibold uppercase tracking-wide text-secondary">
          01 / Identity &amp; Bond
        </span>
      </div>

      {/* Headline */}
      <h1 className="text-4xl font-serif font-bold leading-[1.1] text-foreground mb-6 text-balance">
        Who are you connecting with?
      </h1>

      <div className="flex-1 space-y-4">
        <Dyad you={formData.creatorName ?? ""} partner={formData.partnerName} />

        <div className={cn(PANEL, "space-y-6")}>
          {/* Your name, shown to your partner on their invite */}
          <div className="space-y-2">
            <Label htmlFor="creatorName" className={EYEBROW}>
              Your Name
            </Label>
            <Input
              id="creatorName"
              type="text"
              placeholder="How your partner knows you"
              value={formData.creatorName ?? ""}
              onChange={(e) => setFieldValue("creatorName", e.target.value)}
              className={FIELD}
            />
          </div>

          {/* Past partners */}
          {pastPartners.length > 0 && (
            <div className="space-y-2">
              <p className={EYEBROW}>Your people</p>
              <div className="flex flex-wrap gap-2">
                {pastPartners.map((partner) => (
                  <Button
                    key={partner.id}
                    type="button"
                    size="sm"
                    variant={formData.partnerChoice === partner.id ? "default" : "outline"}
                    onClick={() => pickPartner(partner)}
                    aria-pressed={formData.partnerChoice === partner.id}
                    className={CHIP}
                  >
                    {partner.name}
                  </Button>
                ))}
                <Button
                  type="button"
                  size="sm"
                  variant={formData.partnerChoice === "new" ? "default" : "outline"}
                  onClick={() => {
                    choose("new");
                    if (picked) setFieldValue("partnerName", "");
                  }}
                  aria-pressed={formData.partnerChoice === "new"}
                  className={CHIP}
                >
                  Someone new
                </Button>
              </div>
            </div>
          )}

          {/* Partner's Name */}
          <div className="space-y-2">
            <Label htmlFor="partnerName" className={EYEBROW}>
              Partner&apos;s Name
            </Label>
            <Input
              id="partnerName"
              type="text"
              placeholder="e.g. David Miller"
              value={formData.partnerName}
              onChange={(e) => setFieldValue("partnerName", e.target.value)}
              className={cn(FIELD, partnerNameError && "border-destructive")}
              aria-invalid={!!partnerNameError}
              aria-describedby={partnerNameError ? "partnerName-error" : undefined}
            />
            {partnerNameError && (
              <p
                id="partnerName-error"
                className="text-sm text-destructive"
                role="alert"
              >
                {partnerNameError}
              </p>
            )}
            {picked && (
              <p className="text-xs text-muted-foreground">
                {picked.talk_count > 0
                  ? `This talk joins your earlier talks with ${picked.name}.`
                  : `This is your first talk with ${picked.name}.`}
              </p>
            )}
            {sameName && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <span>You already have a {sameName.name} in your people. Same person?</span>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => pickPartner(sameName)}
                  className={CHIP}
                >
                  Same person
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setFieldValue("partnerChoice", "new")}
                  className={CHIP}
                >
                  Someone new
                </Button>
              </div>
            )}
          </div>
        </div>

        {/* Relationship Context */}
        <div className={cn(PANEL, "space-y-2")}>
          <Label htmlFor="relationshipContext" className={EYEBROW}>
            Relationship &amp; Context
          </Label>
          <Textarea
            id="relationshipContext"
            placeholder="Describe your bond and any history (e.g. co-founders, three years in, high trust but recent friction)"
            value={formData.relationshipContext}
            onChange={(e) =>
              setFieldValue("relationshipContext", e.target.value)
            }
            className={cn(
              "rounded-xl border-transparent bg-card font-serif text-lg md:text-lg shadow-none placeholder:font-serif placeholder:text-muted-foreground/70",
              relationshipContextError && "border-destructive"
            )}
            aria-invalid={!!relationshipContextError}
            aria-describedby={
              relationshipContextError ? "relationshipContext-error" : undefined
            }
            rows={4}
          />
          {relationshipContextError && (
            <p
              id="relationshipContext-error"
              className="text-sm text-destructive"
              role="alert"
            >
              {relationshipContextError}
            </p>
          )}
          {picked?.relationship_suggested &&
            formData.relationshipContext === picked.relationship_context && (
              <p className="text-xs text-muted-foreground" data-testid="context-prefilled">
                Filled in from your chat with {picked.name}. Edit it to fit.
              </p>
            )}
          <p className="text-xs text-muted-foreground">
            {formData.relationshipContext.length}/500 characters
          </p>
        </div>
      </div>

      {/* CTA */}
      <div className="mt-8">
        <Button
          onClick={handleContinue}
          size="lg"
          className="w-full rounded-xl normal-case tracking-normal text-base font-semibold shadow-md"
        >
          Continue to Setup
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
