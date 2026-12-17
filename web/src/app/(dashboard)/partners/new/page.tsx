"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Camera, Check, Plus } from "lucide-react";
import { cn } from "@/lib/utils";
import { addPartner, parseError, setPartnerPhoto } from "@/lib/api";

const SUGGESTED_TAGS = ["Life Partner", "Co-Parent", "Family", "Professional", "Friend"];
const PHOTO_TYPES = ["image/png", "image/jpeg", "image/webp"];
const MAX_PHOTO_BYTES = 2 * 1024 * 1024;

/**
 * Add someone yourself, before any talk, in two steps as in the Stitch
 * "Add Partner" screens: who they are (name and picture), then how you'd
 * describe the bond (a few lines and tags). Only you see what you write.
 */
export default function AddPartnerPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [step, setStep] = React.useState<1 | 2>(1);
  const [name, setName] = React.useState("");
  const [photo, setPhoto] = React.useState<File | null>(null);
  const [photoUrl, setPhotoUrl] = React.useState<string | null>(null);
  const [context, setContext] = React.useState("");
  const [tags, setTags] = React.useState<string[]>([]);
  const [customTag, setCustomTag] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const nameInput = React.useRef<HTMLInputElement>(null);
  const fileInput = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!photo) {
      setPhotoUrl(null);
      return;
    }
    const url = URL.createObjectURL(photo);
    setPhotoUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  const firstName = name.trim().split(/\s+/)[0] || "them";

  function pickPhoto(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!PHOTO_TYPES.includes(file.type)) {
      setError("Choose a PNG, JPEG or WebP picture.");
      return;
    }
    if (file.size > MAX_PHOTO_BYTES) {
      setError("Choose a picture under 2 MB.");
      return;
    }
    setError(null);
    setPhoto(file);
  }

  function next(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("Add their name.");
      nameInput.current?.focus();
      return;
    }
    setError(null);
    setStep(2);
  }

  function toggleTag(tag: string) {
    setTags((current) =>
      current.includes(tag) ? current.filter((t) => t !== tag) : [...current, tag].slice(0, 8),
    );
  }

  function addCustomTag() {
    const tag = (customTag ?? "").trim().slice(0, 30);
    if (tag && !tags.includes(tag)) setTags((current) => [...current, tag].slice(0, 8));
    setCustomTag(null);
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const partner = await addPartner({
        name: name.trim(),
        relationship_context: context.trim(),
        tags,
      });
      if (photo) {
        try {
          await setPartnerPhoto(partner.id, photo);
        } catch {
          // They're added; the picture can be tried again later.
        }
      }
      await queryClient.invalidateQueries({ queryKey: ["partners"] });
      router.push(`/partners/${partner.id}`);
    } catch (err) {
      setError(parseError(err).message);
      setSaving(false);
    }
  }

  const customTags = tags.filter((tag) => !SUGGESTED_TAGS.includes(tag));

  return (
    <div className="relative mx-auto flex min-h-[calc(100dvh-6rem)] w-full max-w-xl flex-col overflow-x-clip px-6 pb-12 md:px-10">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute left-1/2 top-0 -z-10 h-64 w-[120%] -translate-x-1/2 rounded-b-[50%] bg-gradient-to-b from-primary/5 to-transparent blur-3xl"
      />
      <header className="flex items-center justify-between py-6">
        {step === 1 ? (
          <Link
            href="/partners"
            aria-label="Back to partners"
            className="-ml-2 flex h-11 w-11 items-center justify-center rounded-full hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ArrowLeft className="h-6 w-6" aria-hidden="true" />
          </Link>
        ) : (
          <button
            type="button"
            onClick={() => setStep(1)}
            aria-label="Back to their name"
            className="-ml-2 flex h-11 w-11 items-center justify-center rounded-full hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ArrowLeft className="h-6 w-6" aria-hidden="true" />
          </button>
        )}
        <p className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Step {step} of 2
        </p>
        <span className="w-8" aria-hidden="true" />
      </header>

      {step === 1 ? (
        <form onSubmit={next} className="flex flex-1 flex-col" noValidate>
          <h1 className="font-serif text-[40px] font-bold leading-[1.1]">Who are we supporting?</h1>
          <p className="mt-3 text-base leading-relaxed text-muted-foreground">
            Someone you&apos;d like to talk things through with. Only you see what you add here.
          </p>

          <div className="mt-10 flex justify-center">
            <button
              type="button"
              onClick={() => fileInput.current?.click()}
              className="flex h-40 w-40 items-center justify-center overflow-hidden rounded-full border-2 border-dashed border-primary/30 bg-card shadow-card ring-8 ring-card/60 transition-colors hover:border-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-label={photo ? "Change their picture" : "Add a picture (optional)"}
            >
              {photoUrl ? (
                // eslint-disable-next-line @next/next/no-img-element -- a local preview
                <img src={photoUrl} alt="" className="h-full w-full object-cover" />
              ) : (
                <span className="flex flex-col items-center gap-2 text-primary">
                  <Camera className="h-9 w-9" aria-hidden="true" />
                  <span className="text-xs font-bold uppercase tracking-[0.2em]">Upload</span>
                </span>
              )}
            </button>
            <input
              ref={fileInput}
              type="file"
              accept={PHOTO_TYPES.join(",")}
              className="sr-only"
              tabIndex={-1}
              aria-hidden="true"
              onChange={pickPhoto}
              data-testid="partner-photo-input"
            />
          </div>

          <label htmlFor="partner-name" className="sr-only">
            Their name
          </label>
          <input
            id="partner-name"
            ref={nameInput}
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={80}
            autoComplete="off"
            placeholder="Their name"
            aria-invalid={Boolean(error) && !name.trim()}
            className="mt-12 w-full border-b border-border bg-transparent pb-3 font-serif text-4xl placeholder:text-muted-foreground/40 focus:border-primary focus:outline-none"
          />

          {error && (
            <p role="alert" className="mt-3 text-sm text-destructive">
              {error}
            </p>
          )}

          <div className="mt-auto pt-10">
            <button
              type="submit"
              className="flex h-14 w-full items-center justify-center gap-2 rounded-xl bg-primary text-lg font-bold text-primary-foreground shadow-card transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              Next
              <ArrowRight className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>
        </form>
      ) : (
        <form onSubmit={save} className="flex flex-1 flex-col">
          <h1 className="font-serif text-[32px] font-bold leading-tight">Relationship context</h1>
          <p className="mt-3 text-base leading-relaxed text-muted-foreground">
            Describe your bond with {firstName} and anything going on between you that Diadi should
            know. Only you see this.
          </p>

          <label htmlFor="partner-context" className="sr-only">
            Your bond with {firstName}
          </label>
          <textarea
            id="partner-context"
            value={context}
            onChange={(event) => setContext(event.target.value)}
            maxLength={2000}
            placeholder="E.g., we've been close friends for 10 years but recently started working together, which has added some tension…"
            className="mt-8 h-48 w-full resize-none rounded-2xl border-2 border-transparent bg-card p-5 text-lg shadow-card outline-none transition-colors placeholder:text-muted-foreground/40 focus:border-primary/30"
          />

          <fieldset className="mt-8">
            <legend className="mb-4 ml-1 text-sm font-bold uppercase tracking-wider text-muted-foreground">
              Tags
            </legend>
            <div className="flex flex-wrap gap-3">
              {[...SUGGESTED_TAGS, ...customTags].map((tag) => {
                const on = tags.includes(tag);
                return (
                  <button
                    key={tag}
                    type="button"
                    aria-pressed={on}
                    onClick={() => toggleTag(tag)}
                    className={cn(
                      "flex items-center gap-2 rounded-full px-5 py-2.5 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      on
                        ? "border-2 border-primary bg-primary/10 font-semibold text-primary"
                        : "border border-border bg-card font-medium text-muted-foreground hover:border-primary/40 hover:text-primary",
                    )}
                  >
                    {tag}
                    {on && <Check className="h-4 w-4" aria-hidden="true" />}
                  </button>
                );
              })}
              {customTag === null ? (
                <button
                  type="button"
                  onClick={() => setCustomTag("")}
                  aria-label="Add your own tag"
                  className="flex items-center justify-center rounded-full border border-dashed border-border px-4 py-2.5 text-muted-foreground transition-colors hover:border-primary/50 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Plus className="h-5 w-5" aria-hidden="true" />
                </button>
              ) : (
                <input
                  autoFocus
                  value={customTag}
                  maxLength={30}
                  aria-label="Your own tag"
                  placeholder="Your own tag"
                  onChange={(event) => setCustomTag(event.target.value)}
                  onBlur={addCustomTag}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      addCustomTag();
                    }
                    if (event.key === "Escape") setCustomTag(null);
                  }}
                  className="w-40 rounded-full border border-primary/40 bg-card px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
              )}
            </div>
          </fieldset>

          {error && (
            <p role="alert" className="mt-4 text-sm text-destructive">
              {error}
            </p>
          )}

          <div className="mt-auto pt-10">
            <button
              type="submit"
              disabled={saving}
              className="flex h-14 w-full items-center justify-center gap-2 rounded-xl bg-primary text-lg font-bold text-primary-foreground shadow-card transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-60"
            >
              {saving ? "Adding…" : `Add ${firstName}`}
              {!saving && <ArrowRight className="h-5 w-5" aria-hidden="true" />}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
