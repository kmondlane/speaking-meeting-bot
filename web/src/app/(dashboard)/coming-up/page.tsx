import { redirect } from "next/navigation";

/** Coming up is on Home now; old links and bookmarks still work. */
export default function ComingUpPage() {
  redirect("/hub");
}
