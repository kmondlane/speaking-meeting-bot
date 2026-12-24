"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Lock, MessageCircle, PenLine, Phone, UserPlus } from "lucide-react";
import { AccountAvatar, AccountChip } from "@/components/account";
import { getWhatsAppLink } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * The first screen of a new account, in place of an empty hub. Stitch has no
 * welcome design, so this follows its first-run Integrations screen
 * (partner_profile_david_10): a serif headline, a line of explanation, one
 * green card for the main step, and a quiet privacy note at the foot.
 *
 * The order is the product's: bringing people in leads, the two everyday
 * ways in sit under it, and the call stands apart below them as the step for
 * a harder conversation.
 */
export function Welcome() {
  // WhatsApp leads only for an account that may link it; for anyone else,
  // adding someone by hand does. Neither shows until that's known.
  const { data: link, isLoading } = useQuery({
    queryKey: ["whatsapp-link"],
    queryFn: getWhatsAppLink,
    retry: false,
  });
  const canLink = Boolean(link?.can_link);
  // Once linked, its owner goes straight to picking people; otherwise to
  // the account page to link it first.
  const whatsappHref = link?.state === "linked" ? "/partners/import" : "/account#whatsapp";
  return (
    <div className="relative mx-auto flex max-w-md flex-col items-center overflow-x-clip pb-4 text-center">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute left-1/2 top-0 -z-10 h-[420px] w-[140%] -translate-x-1/2 rounded-b-[50%] bg-gradient-to-b from-primary/10 to-transparent blur-3xl"
      />
      <AccountAvatar className="mb-4 self-end" />
      <h1 className="font-serif text-3xl font-bold leading-tight md:text-4xl">
        Welcome to Diadi
      </h1>
      <p className="mt-3 max-w-[340px] text-sm leading-relaxed text-muted-foreground">
        Diadi helps you look after the relationships that matter to you: a partner, family,
        friends, the people you work with. Each person gets a page of their own: how things
        stand between you, what&apos;s worth remembering, and what to say next.
      </p>
      <div className="mt-2">
        <AccountChip />
      </div>

      {isLoading ? null : (
        <>
          {canLink ? (
            <LeadCard
              href={whatsappHref}
              icon={<MessageCircle className="h-9 w-9" strokeWidth={1.5} aria-hidden="true" />}
              title="Bring in my people from WhatsApp"
            >
              Pick the people who matter from your chats. What Diadi learns from them is shown only
              to you.
            </LeadCard>
          ) : (
            <LeadCard
              href="/partners/new"
              icon={<UserPlus className="h-9 w-9" strokeWidth={1.5} aria-hidden="true" />}
              title="Add someone"
            >
              Start with one person who matters to you.{" "}
              {link?.can_export
                ? "You can add your WhatsApp chat with them as an export. What Diadi learns from it is shown only to you."
                : "Only you see what you write about them."}
            </LeadCard>
          )}

          <div className={cn("mt-4 grid w-full gap-3", canLink && "grid-cols-2")}>
            {canLink && (
              <QuietChoice href="/partners/new" icon={<UserPlus className="h-5 w-5" aria-hidden="true" />}>
                Add someone yourself
              </QuietChoice>
            )}
            <QuietChoice href="/write" icon={<PenLine className="h-5 w-5" aria-hidden="true" />}>
              Write a message
            </QuietChoice>
          </div>
        </>
      )}

      {/* Apart from the everyday ways in, and quieter: most days a message is enough. */}
      <Link
        href="/talks/new"
        className="group mt-8 flex w-full items-center gap-4 rounded-2xl border border-border bg-accent/60 px-5 py-4 text-left transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-card text-primary">
          <Phone className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">Plan a call</span>
          <span className="mt-0.5 block text-sm leading-snug text-muted-foreground">
            For the harder conversations. Diadi joins you both as a neutral facilitator.
          </span>
        </span>
        <ArrowRight
          className="h-5 w-5 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5"
          aria-hidden="true"
        />
      </Link>

      <p className="mt-12 flex max-w-[300px] flex-col items-center gap-2 text-[11px] font-bold uppercase tracking-widest text-muted-foreground">
        <Lock className="h-5 w-5" aria-hidden="true" />
        Private to you
        <span className="text-xs font-normal normal-case tracking-normal">
          Nobody you add is told, and nothing is sent to them, unless you invite them to a call.
        </span>
      </p>
    </div>
  );
}

/** The one green card: the main way in. */
function LeadCard({
  href,
  icon,
  title,
  children,
}: {
  href: string;
  icon: React.ReactNode;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <Link
      href={href}
      className="group relative mt-10 block w-full overflow-hidden rounded-2xl bg-gradient-to-br from-[#547d65] to-[#446652] p-8 text-white shadow-elevated transition-transform duration-300 hover:scale-[1.02] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:scale-[0.98]"
    >
      <span
        aria-hidden="true"
        className="absolute right-0 top-0 h-40 w-40 -translate-y-1/2 translate-x-1/3 rounded-full bg-white/10 blur-3xl"
      />
      <span
        aria-hidden="true"
        className="absolute bottom-0 left-0 h-32 w-32 -translate-x-1/4 translate-y-1/3 rounded-full bg-[#D9BFA0]/25 blur-2xl"
      />
      <span className="relative flex flex-col items-center">
        <span className="mb-6 rounded-2xl border border-white/10 bg-white/20 p-4 backdrop-blur-sm">
          {icon}
        </span>
        <span className="mb-3 font-serif text-2xl font-bold">{title}</span>
        <span className="mb-8 max-w-[280px] text-sm font-medium text-white/80">{children}</span>
        <span className="flex h-14 w-14 items-center justify-center rounded-full bg-white text-primary shadow-2xl transition-transform duration-300 group-hover:scale-110">
          <ArrowRight className="h-6 w-6" aria-hidden="true" />
        </span>
      </span>
    </Link>
  );
}

function QuietChoice({
  href,
  icon,
  children,
}: {
  href: string;
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Link
      href={href}
      className="flex flex-col items-center gap-2 rounded-2xl bg-card px-2 py-5 text-center text-sm font-semibold shadow-card transition-shadow hover:shadow-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
    >
      <span className="text-primary">{icon}</span>
      {children}
    </Link>
  );
}
