'use client';

import { SignInGate } from "@/components/account";
import { AppLayout } from "@/components/navigation";
import { ErrorBoundary, PageErrorFallback } from "@/components/error";
import { useRouter } from "next/navigation";
import { usePeopleChanges } from "@/hooks/use-people-changes";

/** Keeps statuses on every screen current as messages arrive (live sync). */
function KeepStatusesCurrent() {
  usePeopleChanges();
  return null;
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();

  return (
    <ErrorBoundary
      fallback={(error, reset) => (
        <PageErrorFallback
          title="Something went wrong"
          message="An error occurred in the dashboard."
          error={error}
          onRetry={reset}
          onGoBack={() => router.back()}
        />
      )}
    >
      <KeepStatusesCurrent />
      <SignInGate>
        <AppLayout>{children}</AppLayout>
      </SignInGate>
    </ErrorBoundary>
  );
}
