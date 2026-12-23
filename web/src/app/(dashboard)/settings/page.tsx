import { redirect } from "next/navigation";

/** Settings is one page now; old links and bookmarks still work. */
export default function OldSettingsPage() {
  redirect("/account");
}
