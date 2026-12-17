"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FileAudio, FileImage, FileText, Lock, Paperclip, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  ACCEPTED_FILE_TYPES,
  addTalkFile,
  fetchTalkFile,
  getPrepNote,
  listTalkFiles,
  parseError,
  removeTalkFile,
  savePrepNote,
} from "@/lib/api";
import type { TalkFileInfo, TalkFileVisibility } from "@/lib/api/types";

const MAX_NOTE = 5000;

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function KindIcon({ kind }: { kind: TalkFileInfo["kind"] }) {
  const className = "h-4 w-4 shrink-0 text-muted-foreground";
  if (kind === "audio") return <FileAudio className={className} aria-hidden="true" />;
  if (kind === "image") return <FileImage className={className} aria-hidden="true" />;
  return <FileText className={className} aria-hidden="true" />;
}

function FileRow({
  talkId,
  file,
  inviteToken,
  partnerName,
}: {
  talkId: string;
  file: TalkFileInfo;
  inviteToken?: string;
  partnerName: string;
}) {
  const queryClient = useQueryClient();
  const [audioUrl, setAudioUrl] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
    };
  }, [audioUrl]);

  const open = useMutation({
    mutationFn: () => fetchTalkFile(talkId, file, inviteToken),
    onSuccess: (blob) => {
      setError(null);
      const url = URL.createObjectURL(blob);
      if (file.kind === "audio") {
        setAudioUrl(url);
        return;
      }
      const link = document.createElement("a");
      link.href = url;
      link.download = file.name;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    },
    onError: (err) => setError(parseError(err).message),
  });

  const remove = useMutation({
    mutationFn: () => removeTalkFile(talkId, file.id, inviteToken),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["talk-files", talkId] }),
    onError: (err) => setError(parseError(err).message),
  });

  const who = file.mine ? "You" : partnerName;

  return (
    <li className="py-2 space-y-2" data-testid="talk-file">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <KindIcon kind={file.kind} />
        <div className="min-w-0 flex-1 basis-32">
          <p className="text-sm font-medium truncate">{file.name}</p>
          <p className="text-xs text-muted-foreground">
            {who} · {formatSize(file.size)}
          </p>
        </div>
        <div className="ml-auto flex items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => open.mutate()}
          disabled={open.isPending}
        >
          {file.kind === "audio" ? "Play" : "Download"}
        </Button>
        {file.mine && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => remove.mutate()}
            disabled={remove.isPending}
            aria-label={`Remove ${file.name}`}
          >
            Remove
          </Button>
        )}
        </div>
      </div>
      {audioUrl && <audio controls src={audioUrl} className="w-full" />}
      {error && (
        <p className="text-xs text-destructive" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

function AddFile({
  talkId,
  visibility,
  inviteToken,
  label,
}: {
  talkId: string;
  visibility: TalkFileVisibility;
  inviteToken?: string;
  label: string;
}) {
  const queryClient = useQueryClient();
  const inputRef = React.useRef<HTMLInputElement>(null);
  const [error, setError] = React.useState<string | null>(null);
  const inputId = `add-file-${visibility}`;

  const add = useMutation({
    mutationFn: (file: File) => addTalkFile(talkId, file, visibility, inviteToken),
    onSuccess: () => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["talk-files", talkId] });
    },
    onError: (err) => setError(parseError(err).message),
    onSettled: () => {
      if (inputRef.current) inputRef.current.value = "";
    },
  });

  return (
    <div className="space-y-1">
      <input
        ref={inputRef}
        id={inputId}
        type="file"
        accept={ACCEPTED_FILE_TYPES}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) add.mutate(file);
        }}
      />
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={add.isPending}
        onClick={() => inputRef.current?.click()}
      >
        <Paperclip className="h-4 w-4 mr-2" aria-hidden="true" />
        {add.isPending ? "Adding…" : label}
      </Button>
      {error && (
        <p className="text-xs text-destructive" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

/**
 * Preparation for a talk: files both people see (the facilitator reads the
 * text ones), and private preparation only its writer sees.
 */
export function TalkPrep({
  talkId,
  partnerName,
  inviteToken,
}: {
  talkId: string;
  partnerName: string;
  inviteToken?: string;
}) {
  const queryClient = useQueryClient();
  const files = useQuery({
    queryKey: ["talk-files", talkId],
    queryFn: () => listTalkFiles(talkId, inviteToken),
  });
  const note = useQuery({
    queryKey: ["prep-note", talkId],
    queryFn: () => getPrepNote(talkId, inviteToken),
  });

  const [draft, setDraft] = React.useState<string | null>(null);
  const text = draft ?? note.data?.text ?? "";
  const dirty = draft !== null && draft !== (note.data?.text ?? "");

  const save = useMutation({
    mutationFn: () => savePrepNote(talkId, text, inviteToken),
    onSuccess: (saved) => {
      queryClient.setQueryData(["prep-note", talkId], saved);
      setDraft(null);
    },
  });

  const shared = (files.data?.files ?? []).filter((f) => f.visibility === "shared");
  const mine = (files.data?.files ?? []).filter((f) => f.visibility === "private");

  return (
    <div className="space-y-4">
      <Card data-testid="shared-files">
        <CardHeader className="p-4 sm:p-6">
          <CardTitle className="flex items-center gap-2 text-lg">
            <Users className="h-5 w-5" aria-hidden="true" />
            Shared files
          </CardTitle>
          <CardDescription>
            You and {partnerName} both see these. The facilitator reads shared text files, like a
            chat export, before the talk. Voice memos, PDFs and pictures are kept for you both to
            open, but the facilitator doesn&apos;t read them.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 p-4 pt-0 sm:p-6 sm:pt-0">
          {files.isError && (
            <p className="text-sm text-destructive" role="alert">
              {parseError(files.error).message}
            </p>
          )}
          {shared.length > 0 ? (
            <ul className="divide-y divide-border">
              {shared.map((file) => (
                <FileRow
                  key={file.id}
                  talkId={talkId}
                  file={file}
                  inviteToken={inviteToken}
                  partnerName={partnerName}
                />
              ))}
            </ul>
          ) : (
            !files.isLoading && <p className="text-sm text-muted-foreground">No shared files yet.</p>
          )}
          <AddFile
            talkId={talkId}
            visibility="shared"
            inviteToken={inviteToken}
            label="Share a file"
          />
        </CardContent>
      </Card>

      <Card data-testid="private-prep">
        <CardHeader className="p-4 sm:p-6">
          <CardTitle className="flex items-center gap-2 text-lg">
            <Lock className="h-5 w-5" aria-hidden="true" />
            Private preparation
          </CardTitle>
          <CardDescription>
            Only you see this. It isn&apos;t shared with {partnerName} or the facilitator.
            {inviteToken &&
              " The invite link doesn't open it: it stays in this browser, or on your account if you sign in."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 p-4 pt-0 sm:p-6 sm:pt-0">
          <Link
            href={
              inviteToken
                ? `/invite/${encodeURIComponent(inviteToken)}/prepare`
                : `/talks/${encodeURIComponent(talkId)}/prepare`
            }
            className="flex min-h-11 items-center justify-between gap-3 rounded-2xl bg-primary/10 px-4 py-3 text-sm font-medium text-foreground hover:bg-primary/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span>
              Get ready with Diadi
              <span className="block text-xs font-normal text-muted-foreground">
                Where it could get hard, opening lines, and a check on what you want to say
              </span>
            </span>
            <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
          </Link>
          <div className="space-y-2">
            <Label htmlFor="prep-note">Your notes</Label>
            <Textarea
              id="prep-note"
              value={text}
              maxLength={MAX_NOTE}
              rows={4}
              placeholder="What you want to say, what you want to understand, what matters most to you"
              onChange={(event) => setDraft(event.target.value)}
            />
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs text-muted-foreground" aria-live="polite">
                {save.isError
                  ? parseError(save.error).message
                  : dirty
                    ? "Not saved yet"
                    : note.data?.updated_at
                      ? "Saved"
                      : ""}
              </span>
              <Button
                type="button"
                size="sm"
                onClick={() => save.mutate()}
                disabled={!dirty || save.isPending}
              >
                {save.isPending ? "Saving…" : "Save notes"}
              </Button>
            </div>
          </div>
          {mine.length > 0 && (
            <ul className="divide-y divide-border">
              {mine.map((file) => (
                <FileRow
                  key={file.id}
                  talkId={talkId}
                  file={file}
                  inviteToken={inviteToken}
                  partnerName={partnerName}
                />
              ))}
            </ul>
          )}
          <AddFile
            talkId={talkId}
            visibility="private"
            inviteToken={inviteToken}
            label="Add a private file"
          />
        </CardContent>
      </Card>
    </div>
  );
}
