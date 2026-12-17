import Link from "next/link";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-6">
      <div className="text-center space-y-4 max-w-md">
        <h1 className="font-serif text-2xl font-semibold">Page not found</h1>
        <p className="text-muted-foreground">
          This address doesn&apos;t match a page in Diadi. If someone sent you a link, ask them to
          send it again.
        </p>
        <Button asChild variant="outline">
          <Link href="/hub">Go home</Link>
        </Button>
      </div>
    </div>
  );
}
