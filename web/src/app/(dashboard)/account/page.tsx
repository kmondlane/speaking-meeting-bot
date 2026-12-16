"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Mail, Trash2 } from "lucide-react";
import { SignInForm, devPath } from "@/components/account";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { getWhatsAppDeploymentStatus, parseError } from "@/lib/api";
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
    <div className="mx-auto max-w-xl space-y-6 p-4 md:p-8">
      <h1 className="font-serif text-3xl font-semibold">Your account</h1>
      {emailChanged && data?.signed_in && (
        <p role="status" className="text-sm">
          Your email is now {data.email}. Sign in with it from now on.
        </p>
      )}
      {isLoading || !data ? null : data.signed_in ? (
        <SignedIn email={data.email ?? ""} name={data.name ?? ""} />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle className="font-serif text-xl">Sign in</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Right now your talks live in this browser. Sign in with your email to keep them,
              your partners and your check-ins on any device. If you lose this device, signing in
              again gets everything back.
            </p>
            {data.sign_in_available ? (
              <SignInForm next="/account" askName />
            ) : (
              <SignInUnavailable />
            )}
          </CardContent>
        </Card>
      )}
      <WhatsAppLine />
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

const WHATSAPP_STATE: Record<string, string> = {
  off: "off",
  linked: "linked",
  not_linked: "not linked",
  unreachable: "can't be reached right now",
};

/** Read-only: whether this Diadi's own WhatsApp number is linked. */
function WhatsAppLine() {
  const { data } = useQuery({
    queryKey: ["whatsapp-deployment"],
    queryFn: getWhatsAppDeploymentStatus,
    retry: false,
  });
  if (!data) return null;
  return (
    <p id="whatsapp" className="flex scroll-mt-24 items-center gap-2 text-sm text-muted-foreground">
      <span
        aria-hidden="true"
        className={cn(
          "h-2 w-2 shrink-0 rounded-full",
          data.state === "linked"
            ? "bg-status-active"
            : data.state === "unreachable"
              ? "bg-status-warning"
              : "bg-muted-foreground/50",
        )}
      />
      WhatsApp: {WHATSAPP_STATE[data.state] ?? data.state}
    </p>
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
  const rename = useMutation({ mutationFn: () => renameAccount(newName.trim()), onSuccess: afterChange });
  const leave = useMutation({
    mutationFn: signOut,
    onSuccess: () => {
      afterChange();
      router.push("/hub");
    },
  });
  const remove = useMutation({
    mutationFn: deleteAccount,
    onSuccess: () => {
      afterChange();
      router.push("/hub");
    },
  });

  return (
    <>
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

      <Card>
        <CardHeader>
          <CardTitle className="font-serif text-xl">Delete your account</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <p className="text-muted-foreground">
            This deletes every talk you started, with its summary, notes and check-ins, and their
            invite links stop working. On talks you were invited to, it removes your check-ins,
            your email address and your choice to remember them. Your partner keeps their side and
            the notes you both wrote.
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
    </>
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
