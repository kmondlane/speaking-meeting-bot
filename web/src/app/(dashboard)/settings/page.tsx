"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ChevronRight, Disc, Link2, Lock, UserRound } from "lucide-react";
import { getAccount, getPreferences, parseError, savePreferences, signOut } from "@/lib/api";
import type { Preferences } from "@/lib/api/types";
import { RecordingDeletions } from "@/components/talk/recording-deletions";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Settings, after the Stitch screen user_hq_profile_2.
 *
 * Left out of the design: Security (sign-in is by emailed link, so there's
 * no password to manage), Global privacy filters and Default tones (Diadi
 * has neither), Data export (not built yet), and the version line.
 */

type Persona = NonNullable<Preferences["facilitator"]>;

const ROLES: { id: Persona; name: string; about: string }[] = [
  { id: "neutral_mediator", name: "Neutral", about: "Keeps things even and never takes a side." },
  { id: "deep_empath", name: "Empathetic", about: "Slows down for feelings and checks you both feel heard." },
  { id: "decision_catalyst", name: "Decisive", about: "Keeps you moving toward a decision." },
];

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="rounded-3xl bg-card p-5 shadow-sm">
      <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">{title}</h2>
      <div className="mt-2 divide-y divide-border">{children}</div>
    </section>
  );
}

function Row({ href, icon: Icon, label, detail }: { href: string; icon: typeof UserRound; label: string; detail?: string }) {
  return (
    <Link
      href={href}
      className="flex min-h-14 items-center gap-3 py-3 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Icon className="h-5 w-5 text-muted-foreground" aria-hidden="true" />
      <span className="flex-1">
        {label}
        {detail && <span className="block text-xs text-muted-foreground">{detail}</span>}
      </span>
      <ChevronRight className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
    </Link>
  );
}

function FacilitatorRole() {
  const queryClient = useQueryClient();
  const prefs = useQuery({ queryKey: ["preferences"], queryFn: getPreferences });
  const save = useMutation({
    mutationFn: (facilitator: Persona) => savePreferences({ facilitator }),
    onSuccess: (saved) => queryClient.setQueryData(["preferences"], saved),
  });
  const chosen = save.variables ?? prefs.data?.facilitator ?? null;

  return (
    <section aria-label="Facilitator" className="rounded-3xl bg-card p-5 shadow-sm">
      <h2 id="facilitator-heading" className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
        Facilitator
      </h2>
      <p className="mt-2 text-sm text-muted-foreground">
        Diadi joins your calls as a facilitator, for the conversations that are harder to have
        on your own. This is the role new calls start with; you can still change it for each
        call.
      </p>
      <div role="radiogroup" aria-labelledby="facilitator-heading" className="mt-3 space-y-2">
        {ROLES.map((role) => (
          <button
            key={role.id}
            type="button"
            role="radio"
            aria-checked={chosen === role.id}
            disabled={save.isPending || prefs.isLoading}
            onClick={() => save.mutate(role.id)}
            className={cn(
              "flex min-h-14 w-full flex-col rounded-2xl border px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              chosen === role.id ? "border-primary bg-primary/10" : "hover:bg-muted",
            )}
          >
            <span className="font-medium">{role.name}</span>
            <span className="text-xs text-muted-foreground">{role.about}</span>
          </button>
        ))}
      </div>
      <p className="mt-2 text-xs text-muted-foreground" aria-live="polite">
        {save.isError ? parseError(save.error).message : save.isSuccess ? "Saved" : ""}
      </p>
    </section>
  );
}

export default function SettingsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const account = useQuery({ queryKey: ["account"], queryFn: getAccount });
  const leave = useMutation({
    mutationFn: signOut,
    onSuccess: async () => {
      // Nothing the account could see stays in this tab's memory.
      queryClient.removeQueries({ type: "inactive" });
      await queryClient.invalidateQueries();
      router.push("/hub");
    },
  });

  return (
    <div className="page page-wide space-y-5">
      <Link
        href="/you"
        aria-label="Back to your profile"
        className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ArrowLeft className="h-5 w-5" aria-hidden="true" />
      </Link>
      <h1 className="font-serif text-4xl font-bold">Settings</h1>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-start lg:gap-8">
        <div className="min-w-0 space-y-5">
          <Group title="Account">
            <Row
              href="/account"
              icon={UserRound}
              label="Personal info"
              detail={account.data?.signed_in ? account.data.email ?? undefined : "Not signed in"}
            />
          </Group>

          <Group title="Data and privacy">
            <Row href="/account#whatsapp" icon={Link2} label="Manage integrations" detail="WhatsApp" />
            <div className="flex gap-3 py-3 text-sm">
              <Lock className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
              <p>
                Diadi keeps the messages of the people you bring in, encrypted on its server, and analyses
                them for you. Only you see the analysis. It also keeps when they call you on WhatsApp,
                and the notes and links you add about them, which it doesn&apos;t read. Remove someone and Diadi deletes all of it.
              </p>
            </div>
            <div className="flex gap-3 py-3 text-sm">
              <Disc className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
              <p>
                Calls with Diadi are recorded and transcribed by MeetingBaas, the service that brings Diadi
                into your meeting. You both agree before a call starts. MeetingBaas holds the recording and
                transcript. Delete a call you set up and Diadi has MeetingBaas delete them too; otherwise
                MeetingBaas deletes them on its own schedule.
              </p>
            </div>
            <RecordingDeletions className="mt-3" />
          </Group>
        </div>

        <FacilitatorRole />
      </div>

      {account.data?.signed_in && (
        <>
          <Button
            type="button"
            className="h-14 w-full rounded-full text-base lg:w-auto lg:px-12"
            disabled={leave.isPending}
            onClick={() => leave.mutate()}
          >
            {leave.isPending ? "Signing out…" : "Sign out"}
          </Button>
          {leave.isError && (
            <p role="alert" className="text-sm text-destructive">
              {parseError(leave.error).message}
            </p>
          )}
        </>
      )}
    </div>
  );
}
