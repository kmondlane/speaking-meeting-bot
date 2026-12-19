"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Paperclip, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { KindIcon, download, formatSize } from "@/components/common/files";
import {
  ACCEPTED_FILE_TYPES,
  addPartnerFile,
  fetchPartnerFile,
  listPartnerFiles,
  parseError,
  removePartnerFile,
} from "@/lib/api";
import type { PartnerDetail, PartnerFile } from "@/lib/api/types";

/**
 * Your own files about someone, under Keep in mind: notes kept elsewhere,
 * pictures, voice memos, PDFs. Only you see them and Diadi doesn't read them.
 */

const filesKey = (partnerId: string) => ["partner-files", partnerId];

export function usePartnerFiles(partner: PartnerDetail) {
  return useQuery({
    queryKey: filesKey(partner.id),
    queryFn: () => listPartnerFiles(partner.id),
    enabled: partner.source !== "talk",
    retry: false,
  });
}

export function PartnerFileList({ partner, files }: { partner: PartnerDetail; files: PartnerFile[] }) {
  return (
    <ul className="divide-y divide-border/60" aria-label="Your files">
      {files.map((file) => (
        <FileRow key={file.id} file={file} partner={partner} />
      ))}
    </ul>
  );
}

function addedOn(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** What an opened file shows in place. A PDF is handed to the browser instead. */
interface Opened {
  url: string;
  text: string | null;
}

function FileRow({ file, partner }: { file: PartnerFile; partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const [opened, setOpened] = React.useState<Opened | null>(null);
  const [confirming, setConfirming] = React.useState(false);
  React.useEffect(() => {
    if (!opened) return;
    return () => URL.revokeObjectURL(opened.url);
  }, [opened]);

  const open = useMutation({
    mutationFn: async () => {
      const blob = await fetchPartnerFile(partner.id, file);
      const text = file.kind === "text" ? await blob.text() : null;
      return { url: URL.createObjectURL(blob), text };
    },
    onSuccess: (result) => {
      if (file.kind !== "pdf") {
        setOpened(result);
        return;
      }
      download(result.url, file.name);
      setTimeout(() => URL.revokeObjectURL(result.url), 10_000);
    },
  });
  const remove = useMutation({
    mutationFn: () => removePartnerFile(partner.id, file.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: filesKey(partner.id) }),
  });
  const error = open.error ?? remove.error;
  const action = file.kind === "audio" ? "Play" : file.kind === "pdf" ? "Download" : "Open";

  return (
    <li className="py-2">
      <div className="flex items-center gap-3">
        <KindIcon kind={file.kind} />
        <div className="min-w-0 flex-1">
          <p className="font-medium leading-snug [overflow-wrap:anywhere]">{file.name}</p>
          <p className="text-xs text-muted-foreground">
            {formatSize(file.size)} · {addedOn(file.created_at)}
          </p>
        </div>
        <div className="flex shrink-0 items-center">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="min-h-11"
            disabled={open.isPending}
            aria-expanded={file.kind === "pdf" ? undefined : opened !== null}
            aria-label={`${opened ? "Close" : action} ${file.name}`}
            onClick={() => (opened ? setOpened(null) : open.mutate())}
          >
            {open.isPending ? "Opening…" : opened ? "Close" : action}
          </Button>
          <button
            type="button"
            aria-label={`Remove file: ${file.name}`}
            aria-expanded={confirming}
            onClick={() => setConfirming((v) => !v)}
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>
      {confirming && (
        <div role="group" aria-label={`Remove ${file.name}`} className="flex flex-wrap items-center gap-2 pb-1 pt-2">
          <p className="mr-auto text-sm">Delete this file from Diadi?</p>
          <Button
            type="button"
            size="sm"
            variant="destructive"
            className="min-h-11"
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            {remove.isPending ? "Deleting…" : "Delete"}
          </Button>
          <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={() => setConfirming(false)}>
            Keep
          </Button>
        </div>
      )}
      {opened && file.kind === "image" && (
        // eslint-disable-next-line @next/next/no-img-element -- a private file, held in the page only
        <img src={opened.url} alt={file.name} className="mt-2 max-h-96 w-full rounded-2xl bg-muted/60 object-contain" />
      )}
      {opened && file.kind === "audio" && <audio controls src={opened.url} className="mt-2 w-full" />}
      {opened && opened.text !== null && (
        <p
          tabIndex={0}
          role="region"
          aria-label={file.name}
          className="mt-2 max-h-80 overflow-y-auto whitespace-pre-wrap rounded-2xl bg-muted/60 px-4 py-3 text-sm [overflow-wrap:anywhere] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {opened.text}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(error).message}
        </p>
      )}
    </li>
  );
}

/** Add one or more files. Each is sent by itself, so one refused doesn't stop the rest. */
export function AddPartnerFiles({ partner }: { partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const input = React.useRef<HTMLInputElement>(null);
  const [problems, setProblems] = React.useState<string[]>([]);
  const add = useMutation({
    mutationFn: async (files: File[]) => {
      const failed: string[] = [];
      for (const file of files) {
        try {
          await addPartnerFile(partner.id, file);
        } catch (err) {
          const { message } = parseError(err);
          failed.push(message.startsWith(file.name) ? message : `${file.name}: ${message}`);
        }
      }
      return failed;
    },
    onMutate: () => setProblems([]),
    onSuccess: setProblems,
    onSettled: () => {
      if (input.current) input.current.value = "";
      return queryClient.invalidateQueries({ queryKey: filesKey(partner.id) });
    },
  });
  return (
    <>
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPTED_FILE_TYPES}
        tabIndex={-1}
        aria-label={`Files about ${partner.name}`}
        className="sr-only"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          if (files.length > 0) add.mutate(files);
        }}
      />
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="min-h-11 rounded-full"
        disabled={add.isPending}
        onClick={() => input.current?.click()}
      >
        <Paperclip className="mr-1.5 h-4 w-4" aria-hidden="true" />
        {add.isPending ? "Adding…" : "Add files"}
      </Button>
      {problems.length > 0 && (
        <ul role="alert" className="basis-full space-y-1 text-sm text-destructive">
          {problems.map((problem) => (
            <li key={problem} className="[overflow-wrap:anywhere]">
              {problem}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
