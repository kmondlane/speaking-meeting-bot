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
  const { formData, setFieldValue, getFieldError, stepErrors } =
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

  const pickPartner = (partner: PartnerSummary) => {
    setFieldValue("partnerChoice", partner.id);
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
      <div className="mb-6">
        <span className="text-xs font-medium tracking-widest text-muted-foreground">
          00 / IDENTITY & BOND
        </span>
      </div>

      {/* Headline */}
      <h1 className="text-3xl md:text-4xl font-serif text-foreground mb-8">
        Who are you connecting with?
      </h1>

      {/* Form fields */}
      <div className="flex-1 space-y-6">
        {/* Your name, shown to your partner on their invite */}
        <div className="space-y-2">
          <Label
            htmlFor="creatorName"
            className="text-xs font-medium tracking-widest text-muted-foreground uppercase"
          >
            Your Name
          </Label>
          <Input
            id="creatorName"
            type="text"
            placeholder="How your partner knows you"
            value={formData.creatorName ?? ""}
            onChange={(e) => setFieldValue("creatorName", e.target.value)}
          />
        </div>

        {/* Past partners */}
        {pastPartners.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs font-medium tracking-widest text-muted-foreground uppercase">
              Talk with someone again
            </p>
            <div className="flex flex-wrap gap-2">
              {pastPartners.map((partner) => (
                <Button
                  key={partner.id}
                  type="button"
                  size="sm"
                  variant={formData.partnerChoice === partner.id ? "default" : "outline"}
                  onClick={() => pickPartner(partner)}
                  aria-pressed={formData.partnerChoice === partner.id}
                >
                  {partner.name}
                </Button>
              ))}
              <Button
                type="button"
                size="sm"
                variant={formData.partnerChoice === "new" ? "default" : "outline"}
                onClick={() => {
                  setFieldValue("partnerChoice", "new");
                  if (picked) setFieldValue("partnerName", "");
                }}
                aria-pressed={formData.partnerChoice === "new"}
              >
                Someone new
              </Button>
            </div>
          </div>
        )}

        {/* Partner's Name */}
        <div className="space-y-2">
          <Label
            htmlFor="partnerName"
            className="text-xs font-medium tracking-widest text-muted-foreground uppercase"
          >
            Partner&apos;s Name
          </Label>
          <Input
            id="partnerName"
            type="text"
            placeholder="e.g. David Miller"
            value={formData.partnerName}
            onChange={(e) => setFieldValue("partnerName", e.target.value)}
            className={partnerNameError ? "border-destructive" : ""}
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
              This talk joins your earlier talks with {picked.name}.
            </p>
          )}
          {sameName && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span>You&apos;ve talked with a {sameName.name} before. Same person?</span>
              <Button type="button" size="sm" variant="outline" onClick={() => pickPartner(sameName)}>
                Same person
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setFieldValue("partnerChoice", "new")}
              >
                Someone new
              </Button>
            </div>
          )}
        </div>

        {/* Relationship Context */}
        <div className="space-y-2">
          <Label
            htmlFor="relationshipContext"
            className="text-xs font-medium tracking-widest text-muted-foreground uppercase"
          >
            Relationship Context
          </Label>
          <Textarea
            id="relationshipContext"
            placeholder="Describe your dynamic (e.g. Co-founders, 3 years working together, high trust but recent friction...)"
            value={formData.relationshipContext}
            onChange={(e) =>
              setFieldValue("relationshipContext", e.target.value)
            }
            className={relationshipContextError ? "border-destructive" : ""}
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
          <p className="text-xs text-muted-foreground">
            {formData.relationshipContext.length}/500 characters
          </p>
        </div>
      </div>

      {/* CTA */}
      <div className="mt-8 pt-6 border-t border-border">
        <Button
          onClick={handleContinue}
          className="w-full md:w-auto"
          disabled={Object.keys(stepErrors).length > 0}
        >
          Continue to Setup
          <ArrowRight className="ml-2 h-4 w-4" />
        </Button>
      </div>
    </div>
  );
}
