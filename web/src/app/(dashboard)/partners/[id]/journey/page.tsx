import { redirect } from "next/navigation";

/** The journey is part of the partner profile now; its old address leads there. */
export default async function JourneyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  redirect(`/partners/${encodeURIComponent(id)}#journey`);
}
