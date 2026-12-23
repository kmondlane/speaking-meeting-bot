"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Mail, Trash2 } from "lucide-react";
import { SignInForm, WhatsAppIntegration, devPath } from "@/components/account";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { parseError } from "@/lib/api";
import { changeEmail, deleteAccount, getAccount, renameAccount, signOut } from "@/lib/api/auth";

/** Your account: who you're signed in as, your name, signing out, and deleting it all. */
export default function AccountPage() {
  return (
    <React.Suspense fallback={null}>
      <Account />
    </React.Suspense>
  );
}

function Account() {
  const emailChanged = useSearchParams().get("email") === "changed";
  const { data, isLoading } = useQuery({ queryKey: ["account"], queryFn: getAccount });

  return (
    <div className="page page-wide space-y-6">
      <h1 className="font-serif text-3xl font-semibold md:text-4xl">Your account</h1>
      <nav aria-label="You" className="-my-2 -ml-1 flex gap-2 text-sm">
        <Link href="/you" className="inline-flex min-h-11 items-center px-1 font-medium text-foreground underline underline-offset-4 hover:text-secondary">
          Your profile
        </Link>
        <Link href="/settings" className="inline-flex min-h-11 items-center px-1 font-medium text-foreground underline underline-offset-4 hover:text-secondary">
          Settings
        </Link>
      </nav>
      {emailChanged && data?.signed_in && (
        <p role="status" className="text-sm">
          Your email is now {data.email}. Sign in with it from now on.
        </p>
      )}
      {isLoading || !data ? null : data.signed_in ? (
        <SignedIn email={data.email ?? ""} name={data.name ?? ""} />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 lg:grid-rows-[auto_1fr] lg:items-start lg:gap-x-8">
        <Card>
          <CardHeader>
            <CardTitle className="font-serif text-xl">Sign in</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Right now your calls live in this browser. Sign in with your email to keep them,
              your people and your check-ins on any device. If you lose this device, signing in
              again gets everything back.
            </p>
            {data.sign_in_available ? (
              <SignInForm next="/account" askName />
            ) : (
              <SignInUnavailable />
            )}
          </CardContent>
        </Card>
        {/* Its heading sits above, so the two cards line up. */}
        <div className="min-w-0 empty:hidden lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:-mt-7">
          <WhatsAppIntegration />
        </div>
        </div>
      )}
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

function SignedIn({ email, name }: { email: string; name: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [newName, setNewName] = React.useState(name);
  const [confirming, setConfirming] = React.useState(false);

  const afterChange = () => {
    queryClient.invalidateQueries();
  };
  // Leaving: nothing the account could see stays in this tab's memory for
  // whoever uses the browser next (partners, chat panels, talks).
  const afterLeaving = () => {
    queryClient.removeQueries({ type: "inactive" });
    afterChange();
  };
  const rename = useMutation({ mutationFn: () => renameAccount(newName.trim()), onSuccess: afterChange });
  const leave = useMutation({
    mutationFn: signOut,
    onSuccess: () => {
      afterLeaving();
      router.push("/hub");
    },
  });
  const remove = useMutation({
    mutationFn: deleteAccount,
    onSuccess: () => {
      afterLeaving();
      router.push("/hub");
    },
  });

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 lg:grid-rows-[auto_1fr] lg:items-start lg:gap-x-8">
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
          <ChangeEmail current={email} />
          <Button variant="outline" disabled={leave.isPending} onClick={() => leave.mutate()}>
            <LogOut className="mr-1 h-4 w-4" aria-hidden="true" />
            Sign out of this device
          </Button>
        </CardContent>
      </Card>

      {/* Integrations before the delete card, which stays last. */}
      <div className="min-w-0 empty:hidden lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:-mt-7">
        <WhatsAppIntegration signedIn />
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="font-serif text-xl">Delete your account</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <p className="text-muted-foreground">
            This deletes every call you started, with its summary, notes and check-ins, and their
            invite links stop working. On calls you were invited to, it removes your check-ins,
            your email address and your choice to remember them. The other person keeps their side and
            the notes you both wrote. Diadi&apos;s copies of those calls&apos; transcripts go too. It
            doesn&apos;t always delete what MeetingBaas holds: that can stay until the days chosen for a
            call are up, or on MeetingBaas&apos;s own schedule. To have it deleted now, delete each call
            you started first.
          </p>
          {!confirming ? (
            <Button variant="ghost" className="text-muted-foreground" onClick={() => setConfirming(true)}>
              <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
              Delete my account
            </Button>
          ) : (
            <div className="space-y-2">
              <p>You can&apos;t undo this.</p>
              <div className="flex gap-2">
                <Button variant="destructive" size="sm" disabled={remove.isPending} onClick={() => remove.mutate()}>
                  Delete everything
                </Button>
                <Button variant="outline" size="sm" onClick={() => setConfirming(false)}>
                  Keep my account
                </Button>
              </div>
            </div>
          )}
          {[leave, remove].map((m, i) =>
            m.isError ? (
              <p key={i} role="alert" className="text-status-error">
                {parseError(m.error).message}
              </p>
            ) : null,
          )}
        </CardContent>
      </Card>
    </div>
  );
}

/**
 * ChangeEmail sends a confirmation link to the new address. Nothing changes
 * until that link is opened, and the old address gets a note when it does.
 */
function ChangeEmail({ current }: { current: string }) {
  const [open, setOpen] = React.useState(false);
  const [email, setEmail] = React.useState("");
  const change = useMutation({ mutationFn: () => changeEmail(email.trim()) });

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
