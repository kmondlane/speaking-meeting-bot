"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { ArtifactList } from "@/components/partners/profile";
import { getAllArtifacts, parseError } from "@/lib/api";
import type { PartnerArtifacts } from "@/lib/api/types";

/**
 * Every file from your talks, by person, after Stitch partner_profile_david_11.
 * Shared files are visible to both of you; private ones only to you. The
 * other person's private files never appear.
 */
export default function ArtifactsPage() {
  const { data, error, isLoading } = useQuery({ queryKey: ["artifacts"], queryFn: getAllArtifacts });

  return (
    <div className="page page-wide flex flex-col">
      <header className="flex items-center justify-between pb-6">
        <Link
          href="/partners"
          aria-label="Back to your people"
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>
      <h1 className="font-serif text-4xl font-bold">Artifacts</h1>
      <p className="mt-2 text-base text-muted-foreground">
        Files from your calls. Shared ones are visible to both of you; private ones only to you.
      </p>

      {isLoading && <div className="mt-8 h-32 animate-pulse rounded-[2rem] bg-muted" aria-busy="true" />}
      {error && (
        <p role="alert" className="mt-8 text-sm text-destructive">
          {parseError(error).message}
        </p>
      )}
      {data && data.people.length === 0 && (
        <p className="mt-8 rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          Files you add to your calls show up here.
        </p>
      )}
      <div className="mt-8 grid grid-cols-1 gap-4 lg:grid-cols-2 lg:items-start">
        {data?.people.map((person, index) => (
          <Person key={person.partner_id} person={person} startOpen={index === 0} />
        ))}
      </div>
    </div>
  );
}

function Person({ person, startOpen }: { person: PartnerArtifacts; startOpen: boolean }) {
  const [open, setOpen] = React.useState(startOpen);
  const shared = person.files.filter((f) => f.visibility === "shared").length;
  const panel = `artifacts-${person.partner_id}`;
  return (
    <section className="rounded-[2rem] border border-border/60 bg-card p-5" aria-label={person.name}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-4 text-left"
      >
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-primary/10 font-serif text-lg font-bold text-secondary">
          {person.name.slice(0, 1).toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-lg font-bold">{person.name}</span>
          <span className="block text-sm text-muted-foreground">
            {person.files.length === 0
              ? "No files yet"
              : `${shared} shared, ${person.files.length - shared} only yours`}
          </span>
        </span>
        <ChevronDown
          className={cn("h-5 w-5 shrink-0 transition-transform", open && "rotate-180")}
          aria-hidden="true"
        />
      </button>
      {open && (
        <div id={panel} className="mt-4">
          <ArtifactList files={person.files} emptyText="No files in your calls yet." />
          <Link
            href={`/partners/${person.partner_id}`}
            className="mt-3 inline-flex min-h-11 items-center text-sm font-bold text-primary hover:underline"
          >
            {person.name}&apos;s page
          </Link>
        </div>
      )}
    </section>
  );
}
