import { redirect } from "next/navigation";

/** The short "Schedule a call" form is the one setup screen now; old links work. */
export default function ScheduleCallPage() {
  redirect("/talks/new?when=later");
}
