"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AudioLines, Check, Play, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import type { FacilitatorPersona, FacilitatorVoice } from "@/types/talk";

/**
 * The voice the facilitator speaks with in a call, each with a clip to play.
 *
 * The clips are stored in public/voices (scripts/make_voice_previews.py), so a
 * tap makes no new speech. Voice IDs live on the server
 * (config/cartesia_voices.py CHOICES). Accents are the ones the voice's maker
 * lists; pitch was measured. Say nothing more about a voice than that.
 */
interface VoiceOption {
  id: FacilitatorVoice;
  name: string;
  description: string;
}

export const VOICE_OPTIONS: VoiceOption[] = [
  { id: "jacqueline", name: "Jacqueline", description: "American woman, higher" },
  { id: "saira", name: "Saira", description: "British woman, higher" },
  { id: "ailsa", name: "Ailsa", description: "Scottish woman, lower" },
  { id: "ronan", name: "Ronan", description: "Irish man, higher" },
  { id: "marvin", name: "Marvin", description: "American man, lower" },
  { id: "alfie", name: "Alfie", description: "British man, lowest" },
];

/** Each facilitator's own voice, used until someone chooses one. */
const OWN_VOICE: Record<
  FacilitatorPersona,
  { choice: FacilitatorVoice } | { name: string; description: string; clip: string }
> = {
  neutral_mediator: { choice: "jacqueline" },
  deep_empath: {
    name: "Deep Empath's own voice",
    description: "American woman",
    clip: "deep_empath",
  },
  decision_catalyst: {
    name: "Decision Catalyst's own voice",
    description: "South African man",
    clip: "decision_catalyst",
  },
};

interface VoiceRow {
  /** Undefined for the facilitator's own voice. */
  value?: FacilitatorVoice;
  name: string;
  description: string;
  clip: string;
}

function rowsFor(persona: FacilitatorPersona): VoiceRow[] {
  const own = OWN_VOICE[persona];
  const choices = VOICE_OPTIONS.map((o) => ({ ...o, value: o.id, clip: o.id }));
  return "clip" in own ? [own, ...choices] : choices;
}

/** The voice a call will have: the one chosen, or the facilitator's own. */
export function currentVoice(persona: FacilitatorPersona, voice?: FacilitatorVoice): VoiceRow {
  const own = OWN_VOICE[persona];
  const value = voice ?? ("choice" in own ? own.choice : undefined);
  const rows = rowsFor(persona);
  return rows.find((row) => row.value === value) ?? rows[0]!;
}

/** Plays one clip at a time; playing another stops the first. */
function useVoicePreview() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const stop = useCallback(() => {
    const current = audio.current;
    audio.current = null;
    current?.pause();
    setPlaying(null);
  }, []);

  const toggle = useCallback(
    (clip: string) => {
      const wasPlaying = audio.current !== null && playing === clip;
      stop();
      setFailed(null);
      if (wasPlaying) return;

      const next = new Audio(`/voices/${clip}.mp3`);
      audio.current = next;
      setPlaying(clip);
      // Only the clip playing now may change what the buttons show.
      const finish = (broken: boolean) => {
        if (audio.current !== next) return;
        audio.current = null;
        setPlaying(null);
        if (broken) setFailed(clip);
      };
      next.onended = () => finish(false);
      // A phone call or the headphones' button pauses it from outside.
      next.onpause = () => finish(false);
      next.onerror = () => finish(true);
      next.play().catch(() => finish(true));
    },
    [playing, stop]
  );

  // Leaving the step stops it.
  useEffect(
    () => () => {
      const current = audio.current;
      audio.current = null;
      current?.pause();
    },
    []
  );

  return { playing, failed, toggle };
}

function PreviewButton({
  name,
  isPlaying,
  onClick,
}: {
  name: string;
  isPlaying: boolean;
  onClick: () => void;
}) {
  const Icon = isPlaying ? Square : Play;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={isPlaying ? `Stop ${name}` : `Play ${name}`}
      className={cn(
        "flex h-11 w-11 shrink-0 items-center justify-center rounded-full border transition-colors",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
        isPlaying
          ? "border-secondary bg-secondary text-secondary-foreground"
          : "border-input bg-card text-foreground hover:bg-accent"
      )}
    >
      <Icon className={cn("h-4 w-4 fill-current", !isPlaying && "ml-0.5")} aria-hidden="true" />
    </button>
  );
}

function PreviewError({ show }: { show: boolean }) {
  return (
    <p role="status" className={cn("text-sm text-destructive", show && "mt-3")}>
      {show ? "That clip didn't play. Check your connection and try again." : ""}
    </p>
  );
}

export interface VoiceSelectorProps {
  persona: FacilitatorPersona;
  value?: FacilitatorVoice;
  onChange: (value: FacilitatorVoice | undefined) => void;
}

export function VoiceSelector({ persona, value, onChange }: VoiceSelectorProps) {
  const { playing, failed, toggle } = useVoicePreview();
  const current = currentVoice(persona, value);

  return (
    <section
      aria-labelledby="facilitator-voice-title"
      className="rounded-card border border-border/70 bg-card p-5 shadow-card"
    >
      <div className="mb-1 flex items-center gap-2">
        <AudioLines className="h-4 w-4 text-secondary" aria-hidden="true" />
        <h2 id="facilitator-voice-title" className="font-serif text-lg font-medium text-foreground">
          Which voice should it have?
        </h2>
      </div>
      <p className="mb-4 text-sm text-muted-foreground">
        Play a few seconds of each. You both hear the one you choose in the call.
      </p>

      <div
        className="grid grid-cols-1 gap-3 sm:grid-cols-2"
        role="radiogroup"
        aria-labelledby="facilitator-voice-title"
      >
        {rowsFor(persona).map((row) => {
          const isSelected = row.clip === current.clip;
          return (
            <div
              key={row.clip}
              className={cn(
                "flex items-center gap-2 rounded-card border pr-3 transition-all",
                "has-[input:focus-visible]:ring-2 has-[input:focus-visible]:ring-ring has-[input:focus-visible]:ring-offset-2",
                !row.value && "sm:col-span-2",
                isSelected
                  ? "border-primary bg-primary/5 shadow-sm"
                  : "border-input bg-background hover:border-muted-foreground/50 hover:bg-accent/50"
              )}
            >
              <label className="relative flex min-w-0 flex-1 cursor-pointer items-center gap-3 p-4 pr-0">
                <input
                  type="radio"
                  name="facilitator-voice"
                  className="sr-only"
                  checked={isSelected}
                  onChange={() => onChange(row.value)}
                />
                <span
                  aria-hidden="true"
                  className={cn(
                    "flex h-5 w-5 shrink-0 items-center justify-center rounded-full border",
                    isSelected
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-muted-foreground/50"
                  )}
                >
                  {isSelected && <Check className="h-3 w-3" strokeWidth={3} />}
                </span>
                <span className="min-w-0">
                  <span className="block font-medium text-foreground">{row.name}</span>
                  <span className="block text-sm text-muted-foreground">{row.description}</span>
                </span>
              </label>
              <PreviewButton
                name={row.name}
                isPlaying={playing === row.clip}
                onClick={() => toggle(row.clip)}
              />
            </div>
          );
        })}
      </div>
      <PreviewError show={failed !== null} />
    </section>
  );
}

/** The chosen voice on Review: tap it to change it, or play it. */
export function VoiceSummary({
  persona,
  value,
  onEdit,
}: {
  persona: FacilitatorPersona;
  value?: FacilitatorVoice;
  onEdit: () => void;
}) {
  const { playing, failed, toggle } = useVoicePreview();
  const voice = currentVoice(persona, value);
  return (
    <div>
      <div className="flex items-center gap-2 rounded-xl bg-muted pr-3">
        <button
          type="button"
          onClick={onEdit}
          aria-label={`Edit the voice: ${voice.name}`}
          className="min-w-0 flex-1 rounded-xl px-4 py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <span className="block text-sm font-medium text-foreground">
            {voice.value ? `Voice: ${voice.name}` : voice.name}
          </span>
          <span className="block text-xs text-muted-foreground">{voice.description}</span>
        </button>
        <PreviewButton
          name={voice.name}
          isPlaying={playing === voice.clip}
          onClick={() => toggle(voice.clip)}
        />
      </div>
      <PreviewError show={failed !== null} />
    </div>
  );
}
