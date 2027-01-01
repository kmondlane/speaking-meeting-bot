"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Disc, Lock, LogOut, Mail, Trash2 } from "lucide-react";
import { ConfirmItsYou, Devices, SignInForm, WhatsAppIntegration, devPath } from "@/components/account";
import { FacilitatorRole } from "@/components/account/facilitator-role";
import { SoFar } from "@/components/account/so-far";
import { WeeklyNote } from "@/components/account/weekly-note";
import { RecordingDeletions } from "@/components/talk/recording-deletions";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, parseError } from "@/lib/api";
import {
  changeEmail,
  deleteAccount,
  getAccount,
  getAccountRecordings,
  renameAccount,
  signOut,
} from "@/lib/api/auth";

/**
 * Settings, the one page for you and your account, after the Stitch "User HQ"
 * screens (user_hq_profile_1, _2). /settings and /you redirect here.
 *
 * Left out of the designs: Security beyond Devices (sign-in is by emailed
 * link, so there's no password to manage), Global privacy filters and Default tones (Diadi
 * has neither), Data export (not built yet), pronouns, a bio, scores and a
 * journal.
 */
export default function SettingsPage() {
  return (
    <React.Suspense fallback={null}>
      <Settings />
    </React.Suspense>
  );
}

function Settings() {
  const emailChanged = useSearchParams().get("email") === "changed";
  const { data, isLoading } = useQuery({ queryKey: ["account"], queryFn: getAccount });

  return (
    <div className="page page-wide space-y-5">
      <h1 className="font-serif text-3xl font-semibold md:text-4xl">Settings</h1>
      {emailChanged && data?.signed_in && (
        <p role="status" className="text-sm">
          Your email is now {data.email}. Sign in with it from now on.
        </p>
      )}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-start lg:gap-8">
        <div className="min-w-0 space-y-5">
          <section aria-label="Account" className="space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">Account</h2>
            {isLoading || !data ? null : data.signed_in ? (
              <SignedIn email={data.email ?? ""} name={data.name ?? ""} recent={data.recent ?? false} />
            ) : (
              <Card>
                <CardHeader>
                  <CardTitle className="font-serif text-xl">Sign in</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-sm text-muted-foreground">
                    Right now your calls live in this browser. Sign in with your email to keep them,
                    your people and your check-ins on any device.
                  </p>
                  {data.sign_in_available ? (
                    <SignInForm next="/account" askName />
                  ) : (
                    <SignInUnavailable />
                  )}
                </CardContent>
              </Card>
            )}
          </section>
          {data?.signed_in && <Devices />}
          {data && <WhatsAppIntegration signedIn={data.signed_in} />}
          <SoFar />
        </div>

        <div className="min-w-0 space-y-5">
          <FacilitatorRole />
          {data?.signed_in && <WeeklyNote email={data.email ?? ""} />}
          <section aria-label="Data and privacy" className="rounded-3xl bg-card p-5 shadow-sm">
            <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
              Data and privacy
            </h2>
            <div className="mt-2 divide-y divide-border">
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
                  into your meeting. You both agree before a call starts, to what the call&apos;s page says is
                  kept and for how long. Delete a call you set up and Diadi deletes any transcript it keeps
                  and has MeetingBaas delete the rest.
                </p>
              </div>
              <RecordingDeletions className="mt-3" />
            </div>
          </section>
        </div>
      </div>

      {/* Deleting stays last, apart from everything else. */}
      {data?.signed_in && <DeleteAccount email={data.email ?? ""} recent={data.recent ?? false} />}
    </div>
  );
}

/** Sign-in is off: no email provider, and the server isn't in development.
 * On the person's own computer, say how to turn it on; elsewhere, just say so. */
function SignInUnavailable() {
  const [local, setLocal] = React.useState(false);
  React.useEffect(() => {
    setLocal(["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname));
  }, []);
  if (!local) {
    return <p className="text-sm text-muted-foreground">Sign-in isn&apos;t set up on this server yet.</p>;
  }
  return (
    <div className="space-y-2 text-sm text-muted-foreground">
      <p>Sign-in isn&apos;t set up on this server yet.</p>
      <p>
        On your own computer, add <code className="font-mono">DIADI_ENV=development</code> to the
        backend&apos;s .env file and restart the backend. The sign-in link then shows on screen
        instead of being emailed.
      </p>
    </div>
  );
}

/** Nothing the account could see stays in this tab's memory for whoever uses
 * the browser next (partners, chat panels, calls). */
function useLeaving() {
  const router = useRouter();
  const queryClient = useQueryClient();
  return () => {
    queryClient.removeQueries({ type: "inactive" });
    queryClient.invalidateQueries();
    router.push("/hub");
  };
}

/** The server wants a link opened just now (it has been a while since this page
 * loaded): look again, and the page asks for one. */
function useAskAgain() {
  const queryClient = useQueryClient();
  return (error: unknown) => {
    if (error instanceof ApiError && error.status === 403) {
      queryClient.invalidateQueries({ queryKey: ["account"] });
    }
  };
}

function SignedIn({ email, name, recent }: { email: string; name: string; recent: boolean }) {
  const queryClient = useQueryClient();
  const [newName, setNewName] = React.useState(name);
  const rename = useMutation({
    mutationFn: () => renameAccount(newName.trim()),
    onSuccess: () => queryClient.invalidateQueries(),
  });
  const afterLeaving = useLeaving();
  const leave = useMutation({ mutationFn: signOut, onSuccess: afterLeaving });

  return (
    <Card>
      <CardContent className="space-y-4 pt-6">
        <p className="text-sm">
          Signed in as <span className="font-medium">{email}</span>
        </p>
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (newName.trim()) rename.mutate();
          }}
        >
          <Label htmlFor="account-name">Your name</Label>
          <div className="flex gap-2">
            <Input
              id="account-name"
              maxLength={100}
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
            />
            <Button type="submit" variant="outline" disabled={rename.isPending || !newName.trim()}>
              Save
            </Button>
          </div>
          {rename.isSuccess && <p className="text-sm text-muted-foreground">Saved.</p>}
        </form>
        <ChangeEmail current={email} recent={recent} />
        <Button variant="outline" disabled={leave.isPending} onClick={() => leave.mutate()}>
          <LogOut className="mr-1 h-4 w-4" aria-hidden="true" />
          Sign out of this device
        </Button>
        {leave.isError && (
          <p role="alert" className="text-sm text-status-error">
            {parseError(leave.error).message}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function DeleteAccount({ email, recent }: { email: string; recent: boolean }) {
  const [confirming, setConfirming] = React.useState(false);
  const afterLeaving = useLeaving();
  const askAgain = useAskAgain();
  const remove = useMutation({
    mutationFn: deleteAccount,
    onSuccess: afterLeaving,
    onError: askAgain,
    retry: false,
  });
  // Nothing is said about recordings, or deleted, until Diadi knows which it will ask for.
  const recordings = useQuery({
    queryKey: ["account-recordings"],
    queryFn: getAccountRecordings,
    staleTime: 0,
  });
  const notAsked = recordings.data?.not_asked ?? 0;

  return (
    <Card className="lg:max-w-[calc(50%-1rem)]">
      <CardHeader>
        <CardTitle className="font-serif text-xl">Delete your account</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="text-muted-foreground">
          This deletes every call you started, with its summary, notes, check-ins and Diadi&apos;s copy
          of its transcript, and their invite links stop working. On calls you were invited to, it
          removes your check-ins, your email address and your choice to remember them. The other person
          keeps their side and the notes you both wrote, and this doesn&apos;t delete those calls&apos; recordings.
        </p>
        {recordings.data && (
          <p className="text-muted-foreground">
            Diadi also asks MeetingBaas, which holds them, to delete the recordings and transcripts of
            calls you started, for the other person too, and keeps asking until MeetingBaas confirms.
            {notAsked > 0 &&
              ` It won’t ask for ${notAsked} of your calls: MeetingBaas keeps ${
                notAsked === 1 ? "that one" : "those"
              } until it deletes them on its own schedule.`}
          </p>
        )}
        {recordings.isError && (
          <p role="alert" className="text-status-error">
            Diadi couldn&apos;t check your recordings just now. Reload the page to delete your account.
          </p>
        )}
        {!confirming ? (
          <Button variant="ghost" className="text-muted-foreground" onClick={() => setConfirming(true)}>
            <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
            Delete my account
          </Button>
        ) : !recent ? (
          <ConfirmItsYou email={email} />
        ) : (
          <div className="space-y-2">
            <p>
              You can&apos;t undo this.
              {recordings.data &&
                ` Recordings and transcripts of calls you started will be deleted, for the other person too${
                  notAsked > 0 ? `, except for ${notAsked === 1 ? "1 call" : `${notAsked} calls`}` : ""
                }.`}
            </p>
            <div className="flex gap-2">
              <Button
                variant="destructive"
                size="sm"
                disabled={remove.isPending || !recordings.data}
                onClick={() => remove.mutate()}
              >
                Delete everything
              </Button>
              <Button variant="outline" size="sm" onClick={() => setConfirming(false)}>
                Keep my account
              </Button>
            </div>
          </div>
        )}
        {remove.isError && recent && (
          <p role="alert" className="text-status-error">
            {parseError(remove.error).message}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * ChangeEmail sends a confirmation link to the new address. Nothing changes
 * until that link is opened, and the old address gets a note when it does.
 */
function ChangeEmail({ current, recent }: { current: string; recent: boolean }) {
  const [open, setOpen] = React.useState(false);
  const [email, setEmail] = React.useState("");
  const askAgain = useAskAgain();
  const change = useMutation({
    mutationFn: () => changeEmail(email.trim()),
    onError: askAgain,
    retry: false,
  });

  if (!open) {
    return (
      <Button variant="link" size="sm" className="block px-0" onClick={() => setOpen(true)}>
        Change your email
      </Button>
    );
  }
  if (change.isSuccess) {
    const devLink = change.data.dev_link ? devPath(change.data.dev_link) : null;
    return (
      <div className="space-y-2 text-sm" role="status">
        <p className="flex items-center gap-2 font-medium">
          <Mail className="h-4 w-4" aria-hidden="true" />
          Check {email.trim()}
        </p>
        <p className="text-muted-foreground">
          Open the link we sent there within 15 minutes to move your account to it. Until then you
          still sign in with {current}.
        </p>
        {devLink && (
          <p>
            <Link href={devLink} className="underline">
              Open the confirmation link (local development only)
            </Link>
          </p>
        )}
      </div>
    );
  }
  if (!recent) return <ConfirmItsYou email={current} />;
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (email.trim()) change.mutate();
      }}
    >
      <Label htmlFor="new-email">New email</Label>
      <div className="flex gap-2">
        <Input
          id="new-email"
          type="email"
          autoComplete="email"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <Button type="submit" variant="outline" disabled={change.isPending || !email.trim()}>
          Send link
        </Button>
      </div>
      {change.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(change.error).message}
        </p>
      )}
    </form>
  );
}
