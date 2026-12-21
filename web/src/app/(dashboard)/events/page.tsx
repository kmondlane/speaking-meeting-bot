import { redirect } from "next/navigation";

/** Events became Coming up, on Home; old links and bookmarks still work. */
export default function EventsPage() {
  redirect("/hub");
}
