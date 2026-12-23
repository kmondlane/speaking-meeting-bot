import { redirect } from "next/navigation";

/** Your profile is part of Settings now; old links and bookmarks still work. */
export default function YouPage() {
  redirect("/account");
}
