"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import {
  getDevices,
  signOutDevice,
  signOutOtherDevices,
  type Device,
} from "@/lib/api/devices";

const KEY = ["devices"];

function nameOf({ browser, system }: Device): string {
  if (browser && system) return `${browser} on ${system}`;
  return browser ?? system ?? "Unknown device";
}

function lastUsed(iso: string): string {
  const day = new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
  return `Last used ${day}`;
}

/** Where the account is signed in, with a way to sign out the others. */
export function Devices() {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({ queryKey: KEY, queryFn: getDevices, staleTime: 0 });
  const signOut = useMutation({
    mutationFn: (id: string | null) => (id ? signOutDevice(id) : signOutOtherDevices()),
    onSuccess: (left) => queryClient.setQueryData(KEY, left),
  });
  const devices = data?.devices ?? [];
  const problem = signOut.error ?? error;

  return (
    <section aria-label="Devices" className="rounded-3xl bg-card p-5 shadow-sm">
      <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">Devices</h2>
      <ul className="mt-2 divide-y divide-border">
        {devices.map((device) => (
          <li key={device.id} className="flex items-center justify-between gap-3 py-3">
            <div className="min-w-0">
              <p className="font-medium">{nameOf(device)}</p>
              <p className="text-sm text-muted-foreground">
                {device.this_device ? "This device" : lastUsed(device.last_used_at)}
              </p>
            </div>
            {!device.this_device && (
              <Button
                variant="outline"
                size="sm"
                aria-label={`Sign out ${nameOf(device)}`}
                disabled={signOut.isPending}
                onClick={() => signOut.mutate(device.id)}
              >
                Sign out
              </Button>
            )}
          </li>
        ))}
      </ul>
      {devices.length > 1 && (
        <Button
          variant="outline"
          className="mt-2"
          disabled={signOut.isPending}
          onClick={() => signOut.mutate(null)}
        >
          Sign out everywhere else
        </Button>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-sm text-status-error">
          {parseError(problem).message}
        </p>
      )}
    </section>
  );
}
