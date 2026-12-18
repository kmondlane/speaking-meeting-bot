"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Lock, MessagesSquare, MessageCircle, UserPlus } from "lucide-react";
import { AccountChip } from "@/components/account";
import { PartnerAvatar } from "@/components/partners";
import { getWhatsAppLink } from "@/lib/api";
import type { PartnerSummary } from "@/lib/api/types";

/**
 * The first screen of a new account, in place of an empty hub. Stitch has no
 * welcome design, so this follows its first-run Integrations screen
 * (partner_profile_david_10): a serif headline, a line of explanation, one
 * green card for the main step, and a quiet privacy note at the foot.
 */
export function Welcome() {
  // Once this Diadi's WhatsApp is linked, its owner goes straight to picking
  // people; otherwise to the account page to link it first.
  const { data: link } = useQuery({
    queryKey: ["whatsapp-link"],
    queryFn: getWhatsAppLink,
    retry: false,
  });
  const whatsappHref =
    link?.can_link && link.state === "linked" ? "/partners/import" : "/account#whatsapp";
  return (
    <div className="relative mx-auto flex max-w-md flex-col items-center overflow-x-clip pb-4 text-center">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute left-1/2 top-0 -z-10 h-[420px] w-[140%] -translate-x-1/2 rounded-b-[50%] bg-gradient-to-b from-primary/10 to-transparent blur-3xl"
      />
      <h1 className="font-serif text-3xl font-bold leading-tight md:text-4xl">
        Welcome to Diadi
      </h1>
      <p className="mt-3 max-w-[340px] text-sm leading-relaxed text-muted-foreground">
        Start with the people who matter. Diadi helps you talk things through with the people
        closest to you, and each one gets a page of their own: how you&apos;re doing, your
        talks, and what to talk about next.
      </p>
      <div className="mt-2">
        <AccountChip />
      </div>

      <Link
        href={whatsappHref}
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
            <MessageCircle className="h-9 w-9" strokeWidth={1.5} aria-hidden="true" />
          </span>
          <span className="mb-2 text-[10px] font-bold uppercase tracking-[0.2em] opacity-70">
            Get started
          </span>
          <span className="mb-3 font-serif text-2xl font-bold">
            Bring in my people from WhatsApp
          </span>
          <span className="mb-8 max-w-[280px] text-sm font-medium text-white/80">
            Pick the people who matter from your chats. What Diadi learns from them is shown only
            to you.
          </span>
          <span className="flex h-14 w-14 items-center justify-center rounded-full bg-white text-primary shadow-2xl transition-transform duration-300 group-hover:scale-110">
            <ArrowRight className="h-6 w-6" aria-hidden="true" />
          </span>
        </span>
      </Link>

      <div className="mt-6 grid w-full grid-cols-2 gap-3">
        <QuietChoice href="/partners/new" icon={<UserPlus className="h-5 w-5" aria-hidden="true" />}>
          Add someone yourself
        </QuietChoice>
        <QuietChoice href="/talks/new" icon={<MessagesSquare className="h-5 w-5" aria-hidden="true" />}>
          Start a talk
        </QuietChoice>
      </div>

      <p className="mt-12 flex max-w-[300px] flex-col items-center gap-2 text-[11px] font-bold uppercase tracking-widest text-muted-foreground">
        <Lock className="h-5 w-5" aria-hidden="true" />
        Private to you
        <span className="text-xs font-normal normal-case tracking-normal">
          Nobody you add is told, and nothing is sent to them, unless you invite them to a talk.
        </span>
      </p>
    </div>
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
      className="flex flex-col items-center gap-2 rounded-2xl bg-card px-3 py-5 text-sm font-semibold shadow-card transition-shadow hover:shadow-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
    >
      <span className="text-primary">{icon}</span>
      {children}
    </Link>
  );
}

/** The people you've added, on a hub with no talks yet. */
export function YourPeople({ partners }: { partners: PartnerSummary[] }) {
  return (
    <section aria-labelledby="your-people-title">
      <div className="mb-4 flex items-baseline justify-between">
        <h2
          id="your-people-title"
          className="font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground"
        >
          Your people
        </h2>
        <Link href="/partners/new" className="-my-3 inline-flex min-h-11 items-center px-1 text-sm font-semibold text-secondary hover:underline">
          Add someone
        </Link>
      </div>
      <ul className="flex gap-4 overflow-x-auto pb-2">
        {partners.map((partner) => (
          <li key={partner.id} className="shrink-0">
            <Link
              href={`/partners/${partner.id}`}
              className="flex w-20 flex-col items-center gap-2 rounded-card p-1 text-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <PartnerAvatar
                partnerId={partner.id}
                name={partner.name}
                hasPhoto={partner.has_photo}
                className="h-16 w-16 text-2xl shadow-card ring-2 ring-card"
              />
              <span className="w-full truncate text-sm font-medium">{partner.name}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
