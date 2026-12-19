import { redirect } from "next/navigation";

/** Events became Coming up; old links and bookmarks still work. */
export default function EventsPage() {
  redirect("/coming-up");
}
