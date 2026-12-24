"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Camera, Check, Loader2, Plus, Sparkles } from "lucide-react";
import {
  PickedNote,
  usePickedPeople,
  useWhatsAppPeople,
  WhatsAppFinder,
  type WhatsAppPerson,
} from "@/components/partners/whatsapp-finder";
import { cn } from "@/lib/utils";
import {
  addPartner,
  describePartner,
  fetchWhatsAppPicture,
  getPartner,
  getWhatsAppImport,
  getWhatsAppLink,
  importWhatsAppChats,
  parseError,
  setPartnerPhoto,
} from "@/lib/api";
import type { PartnerDetail, WhatsAppImportItem } from "@/lib/api/types";

const SUGGESTED_TAGS = ["Life Partner", "Co-Parent", "Family", "Professional", "Friend"];
const PHOTO_TYPES = ["image/png", "image/jpeg", "image/webp"];
const MAX_PHOTO_BYTES = 2 * 1024 * 1024;

/**
 * Add someone yourself, before any talk, in two steps as in the Stitch
 * "Add Partner" screens: who they are (name and picture), then how you'd
 * describe the bond (a few lines and tags). Only you see what you write.
 *
 * The people on the linked WhatsApp who aren't in Diadi yet are listed to
 * tick, and typing a name searches them. With one person ticked, their
 * picture shows, their chat is brought in, and the second step fills in from
 * Diadi's read of it. Every value comes from WhatsApp or that read: when
 * there's nothing to go on, the field stays empty and says why. With several
 * ticked, all are brought in and the progress page follows them.
 */
export default function AddPartnerPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [step, setStep] = React.useState<1 | 2>(1);
  const [name, setName] = React.useState("");
  // Set once their chat is being brought in: they're in Diadi from then on.
  const [broughtIn, setBroughtIn] = React.useState<string | null>(null);
  const [photo, setPhoto] = React.useState<Blob | null>(null);
  // Whether the picture is the one from WhatsApp, not one chosen here.
  const [photoFromWhatsApp, setPhotoFromWhatsApp] = React.useState(false);
  const [photoUrl, setPhotoUrl] = React.useState<string | null>(null);
  const [context, setContext] = React.useState("");
  const [tags, setTags] = React.useState<string[]>([]);
  const [customTag, setCustomTag] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const nameInput = React.useRef<HTMLInputElement>(null);
  const fileInput = React.useRef<HTMLInputElement>(null);
  // Which person the latest picture lookup is for, so a slow one for someone
  // unpicked since is dropped; and whether a picture was chosen by hand.
  const pictureFor = React.useRef<string | null>(null);
  const pictureLookup = React.useRef<Promise<Blob | null> | null>(null);
  const ownPhoto = React.useRef(false);

  const found = useWhatsAppPeople(name);
  const { data: link } = useQuery({
    queryKey: ["whatsapp-link"],
    queryFn: getWhatsAppLink,
    retry: false,
  });
  const picks = usePickedPeople(found.everyone);
  // Nobody shows, or can be brought in, unless the list itself does.
  const picked = found.state === "linked" ? picks.picked : [];
  const only = picked.length === 1 ? picked[0] : undefined;
  const onlyId = only?.chatId ?? null;

  // The picture of the one person ticked. Nobody's is looked up while several
  // are: the server fills those in after bringing them in.
  React.useEffect(() => {
    if (broughtIn || pictureFor.current === onlyId) return;
    pictureFor.current = onlyId;
    pictureLookup.current = null;
    if (ownPhoto.current) return;
    setPhoto(null);
    setPhotoFromWhatsApp(false);
    if (!onlyId) return;
    // No picture: the circle still offers to add one.
    const lookup = fetchWhatsAppPicture(onlyId).catch(() => null);
    pictureLookup.current = lookup;
    void lookup.then((picture) => {
      if (!picture || pictureFor.current !== onlyId || ownPhoto.current) return;
      setPhoto(picture);
      setPhotoFromWhatsApp(true);
    });
  }, [onlyId, broughtIn]);

  const { data: reading } = useQuery({
    queryKey: ["whatsapp-import"],
    queryFn: getWhatsAppImport,
    enabled: broughtIn !== null,
    refetchInterval: (query) => {
      const mine = query.state.data?.people.find((p) => p.partner_id === broughtIn);
      return mine && isSettled(mine) ? false : 1500;
    },
  });
  const theirs = reading?.people.find((p) => p.partner_id === broughtIn) ?? null;
  const settled = theirs !== null && isSettled(theirs);
  const { data: filled } = useQuery({
    queryKey: ["partner-prefill", broughtIn],
    queryFn: () => getPartner(broughtIn ?? ""),
    enabled: broughtIn !== null && settled && theirs?.read === "ready",
    staleTime: Infinity,
  });
  // What was written or ticked here is never replaced by what Diadi read.
  const touched = React.useRef({ context: false, tags: false });
  const [fromChat, setFromChat] = React.useState(false);
  React.useEffect(() => {
    if (!filled?.relationship_suggested) return;
    if (!touched.current.context && filled.relationship_context) {
      setContext(filled.relationship_context);
      setFromChat(true);
    }
    if (!touched.current.tags && filled.tags.length > 0) {
      setTags(filled.tags);
      setFromChat(true);
    }
  }, [filled]);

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
    ownPhoto.current = true;
    setPhotoFromWhatsApp(false);
    setPhoto(file);
  }

  function nameKeys(event: React.KeyboardEvent<HTMLInputElement>) {
    // Enter while searching must not bring in the people ticked so far.
    if (event.key === "Enter" && picked.length > 0) event.preventDefault();
  }

  /** Bring in the picked person's chat; the second step fills in from it. */
  async function bringIn(person: WhatsAppPerson) {
    setSaving(true);
    setError(null);
    try {
      const status = await importWhatsAppChats([person.chatId]);
      const id = status.picked?.[0];
      if (!id) throw new Error("Their chat couldn't be brought in. Try again.");
      queryClient.setQueryData(["whatsapp-import"], status);
      if (status.already_in?.includes(id)) {
        // Added meanwhile, on another screen: what's there stays as it is.
        void queryClient.invalidateQueries({ queryKey: ["partners"] });
        router.push(`/partners/${id}`);
        return;
      }
      // They're in either way; a picture that fails can be added later.
      const keepPicture = async (picture: Blob) => {
        await setPartnerPhoto(id, picture).catch(() => undefined);
        void queryClient.invalidateQueries({ queryKey: ["partners"] });
        void queryClient.invalidateQueries({ queryKey: ["partner", id] });
      };
      if (photo) {
        await keepPicture(photo);
      } else {
        // Still being looked up: keep it when it comes, without waiting.
        void pictureLookup.current?.then((picture) => picture && keepPicture(picture));
      }
      void queryClient.invalidateQueries({ queryKey: ["partners"] });
      setName(person.name);
      setBroughtIn(id);
      setStep(2);
      // Last: they drop out of the list once it knows they're in.
      void queryClient.invalidateQueries({ queryKey: ["whatsapp-chats"] });
      void queryClient.invalidateQueries({ queryKey: ["whatsapp-contacts"] });
    } catch (err) {
      setError(parseError(err).message);
    } finally {
      setSaving(false);
    }
  }

  /** Bring in everyone ticked; the progress page shows how it's going. */
  async function bringInAll(people: WhatsAppPerson[]) {
    setSaving(true);
    setError(null);
    try {
      const status = await importWhatsAppChats(people.map((p) => p.chatId));
      queryClient.setQueryData(["whatsapp-import"], status);
      void queryClient.invalidateQueries({ queryKey: ["partners"] });
      router.push("/partners/import/progress");
    } catch (err) {
      setError(parseError(err).message);
      setSaving(false);
    }
  }

  function next(event: React.FormEvent) {
    event.preventDefault();
    if (only) {
      void bringIn(only);
      return;
    }
    if (picked.length > 0) {
      void bringInAll(picked);
      return;
    }
    if (!name.trim()) {
      setError("Add their name.");
      nameInput.current?.focus();
      return;
    }
    setError(null);
    setStep(2);
  }

  function toggleTag(tag: string) {
    touched.current.tags = true;
    setTags((current) =>
      current.includes(tag) ? current.filter((t) => t !== tag) : [...current, tag].slice(0, 8),
    );
  }

  function addCustomTag() {
    const tag = (customTag ?? "").trim().slice(0, 30);
    if (tag) touched.current.tags = true;
    if (tag && !tags.includes(tag)) setTags((current) => [...current, tag].slice(0, 8));
    setCustomTag(null);
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    await add();
  }

  /** Save them; `withExport` goes straight on to adding their chat export. */
  async function add(withExport = false) {
    setSaving(true);
    setError(null);
    if (broughtIn) {
      try {
        // Saving makes it theirs, so Diadi doesn't guess again: also when
        // they cleared what Diadi filled in. With nothing here yet, the read
        // still fills it in on their page when it's done.
        if (context.trim() || tags.length > 0 || fromChat) {
          await describePartner(broughtIn, { relationship_context: context.trim(), tags });
        }
        await queryClient.invalidateQueries({ queryKey: ["partners"] });
        router.push(`/partners/${broughtIn}`);
      } catch (err) {
        setError(parseError(err).message);
        setSaving(false);
      }
      return;
    }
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
      router.push(`/partners/${partner.id}${withExport ? "/history/export" : ""}`);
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
        {step === 1 || broughtIn ? (
          // Once their chat is coming in they're in Diadi: back is out.
          <Link
            href="/partners"
            aria-label="Back to your people"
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
            Someone who matters to you: a partner, family, a friend, someone you work with. Only you
            see what you add here.
          </p>

          <div className="mt-10 flex justify-center">
            {picked.length > 1 ? (
              // Same size as the picture, so the list stays put while ticking.
              <div className="flex h-40 w-40 flex-col items-center justify-center rounded-full bg-primary/10 text-secondary ring-8 ring-card/60">
                <span className="font-serif text-5xl font-bold">
                  {picked.length.toLocaleString()}
                </span>
                <span className="text-xs font-bold uppercase tracking-[0.2em]">People</span>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => fileInput.current?.click()}
                disabled={saving}
                className="flex h-40 w-40 items-center justify-center overflow-hidden rounded-full border-2 border-dashed border-primary/30 bg-card shadow-card ring-8 ring-card/60 transition-colors hover:border-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                aria-label={
                  photoFromWhatsApp
                    ? "Change their picture, from WhatsApp"
                    : photo
                      ? "Change their picture"
                      : "Add a picture (optional)"
                }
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
            )}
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
            onKeyDown={nameKeys}
            disabled={saving}
            maxLength={80}
            autoComplete="off"
            placeholder={found.state === "linked" ? "Type a name" : "Their name"}
            aria-invalid={Boolean(error) && !name.trim()}
            className="mt-12 w-full border-b border-border bg-transparent pb-3 font-serif text-4xl placeholder:text-muted-foreground/40 focus:border-primary focus:outline-none"
          />

          <WhatsAppFinder found={found} picks={picks} typed={name} disabled={saving} />
          {picked.length > 0 && <PickedNote picked={picked} />}

          <div
            className={cn(
              "mt-auto pt-10",
              // In reach however long the list gets.
              picked.length > 0 &&
                "sticky bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-20 md:bottom-6",
            )}
          >
            {error && (
              <p
                role="alert"
                className="mb-3 rounded-2xl bg-card px-4 py-3 text-sm text-destructive shadow-card"
              >
                {error}
              </p>
            )}
            <button
              type="submit"
              disabled={saving}
              className="flex min-h-14 w-full items-center justify-center gap-2 rounded-full bg-primary px-6 py-3 text-lg font-bold text-primary-foreground shadow-card transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:bg-muted disabled:text-muted-foreground"
            >
              {picked.length === 0
                ? "Next"
                : saving
                  ? "Bringing in…"
                  : `Bring in ${only ? only.name.split(/\s+/)[0] : `${picked.length.toLocaleString()} people`}`}
              {!saving && <ArrowRight className="h-5 w-5" aria-hidden="true" />}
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

          {broughtIn && (
            <p
              role="status"
              data-testid="prefill-status"
              className="mt-6 flex items-start gap-2 rounded-2xl bg-primary/10 px-4 py-3 text-sm leading-relaxed text-secondary"
            >
              {settled ? (
                <Sparkles className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
              )}
              <span>{prefillLine(firstName, theirs, fromChat, filled)}</span>
            </p>
          )}

          <label htmlFor="partner-context" className="sr-only">
            Your bond with {firstName}
          </label>
          <textarea
            id="partner-context"
            value={context}
            onChange={(event) => {
              touched.current.context = true;
              setContext(event.target.value);
            }}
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
              className="flex min-h-14 w-full items-center justify-center gap-2 rounded-full bg-primary px-6 py-3 text-lg font-bold text-primary-foreground shadow-card transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-60"
            >
              {broughtIn
                ? saving
                  ? "Saving…"
                  : "Done"
                : saving
                  ? "Adding…"
                  : `Add ${firstName}`}
              {!saving && <ArrowRight className="h-5 w-5" aria-hidden="true" />}
            </button>
            {!broughtIn && link?.can_export && (
              <button
                type="button"
                disabled={saving}
                onClick={() => void add(true)}
                className="mt-3 flex min-h-14 w-full items-center justify-center rounded-full border border-border bg-card px-6 py-3 text-base font-bold transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-60"
              >
                Add {firstName} and their chat export
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  );
}

/** Nothing more will happen by itself for someone being brought in. */
function isSettled(person: WhatsAppImportItem): boolean {
  if (person.status === "failed") return true;
  return person.status === "done" && person.read !== "reading" && person.read !== null;
}

/** Where filling in the second step stands, saying only what happened. */
function prefillLine(
  firstName: string,
  theirs: WhatsAppImportItem | null,
  fromChat: boolean,
  filled: PartnerDetail | undefined,
): string {
  if (!theirs || !isSettled(theirs)) {
    return theirs?.status === "done"
      ? `Diadi is reading your chat with ${firstName} and fills this in when it's done. You can write your own, or leave it and carry on.`
      : `Bringing in your chat with ${firstName}. You can write your own, or leave it and carry on.`;
  }
  if (theirs.status === "failed") {
    return `${firstName} is in, but their chat couldn't be brought in just now. You can sync it again from their page.`;
  }
  if (fromChat) return "Filled in from your WhatsApp chat. Change anything that isn't right.";
  if (theirs.messages === 0) {
    return `No messages with ${firstName} came through from WhatsApp, so there's nothing to fill this in from.`;
  }
  if (theirs.read === "too_few") {
    return `There are too few messages with ${firstName} to fill this in from.`;
  }
  if (theirs.read === "failed") {
    return `Your chat with ${firstName} is in, but Diadi couldn't read it just now.`;
  }
  if (theirs.read === "ready") {
    if (filled?.relationship_suggested) {
      return `Your chat with ${firstName} is in. What you wrote here stays as it is.`;
    }
    return filled
      ? `Your chat with ${firstName} is in. It doesn't say enough about your bond to fill this in.`
      : "Filling this in…";
  }
  return `Your chat with ${firstName} is in.`;
}
