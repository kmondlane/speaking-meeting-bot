import type { Platform } from "@/types/talk";

/**
 * A call has two links, and each is made in one place:
 *
 * - The invite link is Diadi's. The invited person opens it to say yes, and it
 *   stays their way back to the call. It holds a token the server makes with
 *   the call, so there is none to show before the call exists.
 * - The meeting link is the Google Meet, Zoom or Teams meeting you both join.
 *   It is saved with the call as readMeetingLink returns it, and every page
 *   shows the saved one.
 */

/** Where in the app the invited person opens a call. */
export function invitePath(inviteToken: string): string {
  return `/invite/${encodeURIComponent(inviteToken)}`;
}

/** The invite link to send. Browser only: it uses this site's address. */
export function inviteLink(inviteToken: string): string {
  return `${window.location.origin}${invitePath(inviteToken)}`;
}

export const PLATFORM_NAMES: Record<Platform, string> = {
  meet: "Google Meet",
  zoom: "Zoom",
  teams: "Microsoft Teams",
  diadi: "Diadi",
};

/** Google Meet addresses that aren't one meeting: "new" makes another each time. */
const NOT_A_MEETING = ["new", "landing"];

/**
 * The meeting link in what someone pasted, and whose it is. The platform comes
 * from the link, so the two can't disagree. Takes a link without https://, or
 * a whole invitation with the link in it. Null when there is no such link; the
 * server has the same rules (TalkService._validate_meeting_url).
 */
export function readMeetingLink(text: string): { platform: Platform; url: string } | null {
  for (const word of text.trim().split(/[\s<>"]+/)) {
    const bare = word.replace(/[.,;)]+$/, "");
    if (!bare) continue;
    let url: URL;
    try {
      url = new URL(/^[a-z]+:/i.test(bare) ? bare : `https://${bare}`);
    } catch {
      continue;
    }
    if (url.protocol !== "https:" || url.username || url.port) continue;
    const host = url.hostname;
    // The host itself or a subdomain of it: "evilzoom.us" isn't Zoom.
    const on = (domain: string) => host === domain || host.endsWith(`.${domain}`);
    if (host === "meet.google.com") {
      const code = /^\/([a-z0-9-]+)\/?$/i.exec(url.pathname)?.[1];
      if (!code || NOT_A_MEETING.includes(code.toLowerCase())) continue;
      return { platform: "meet", url: `https://meet.google.com/${code}${url.search}` };
    }
    if (url.pathname === "/") continue;
    if (on("zoom.us") || on("zoom.com")) return { platform: "zoom", url: url.href };
    if (host === "teams.microsoft.com" || host === "teams.live.com") {
      return { platform: "teams", url: url.href };
    }
  }
  return null;
}
