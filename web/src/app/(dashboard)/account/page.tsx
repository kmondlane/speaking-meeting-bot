"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Trash2 } from "lucide-react";
import { SignInForm } from "@/components/account";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { parseError } from "@/lib/api";
import { deleteAccount, getAccount, renameAccount, signOut } from "@/lib/api/auth";

/** Your account: who you're signed in as, your name, signing out, and deleting it all. */
export default function AccountPage() {
  const { data, isLoading } = useQuery({ queryKey: ["account"], queryFn: getAccount });

  return (
    <div className="mx-auto max-w-xl space-y-6 p-4 md:p-8">
      <h1 className="font-serif text-3xl font-semibold">Your account</h1>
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
              <p className="text-sm text-muted-foreground">Sign-in isn&apos;t set up on this server yet.</p>
            )}
          </CardContent>
        </Card>
      )}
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
