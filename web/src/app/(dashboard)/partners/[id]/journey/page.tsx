import { redirect } from "next/navigation";

/** The journey is part of the partner profile now; its old address leads there. */
export default function JourneyPage({ params }: { params: { id: string } }) {
  redirect(`/partners/${encodeURIComponent(params.id)}#journey`);
}
