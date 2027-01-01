import { NextResponse, type NextRequest } from "next/server";

/**
 * One address. Cloud Run answers on two names for the same site, and a sign-in
 * on one doesn't count on the other. Someone who opens a page on any name but
 * DIADI_APP_URL, the one in our emails, is sent there with the path and query
 * kept, invite and sign-in links included.
 *
 * Only pages opened in a browser move. /api (WebSockets too), the app's own
 * files and pages already open carry on where they are. Unset, nothing moves.
 * The answer is a temporary redirect, so the address can change later
 * (docs/diadi-sign-in.md).
 */
export const config = {
  matcher: ["/((?!api/|_next/|.*\\.[a-zA-Z0-9]+$).*)"],
};

const SESSION_COOKIE = "diadi_session";

export async function proxy(request: NextRequest): Promise<NextResponse> {
  const home = homeAddress();
  if (!home || !opensAPage(request) || isAt(home, request)) return NextResponse.next();

  const stays = await madeSomethingHere(request);
  if (stays) return stays;

  // Set part by part: a path like "//site" must not become another host.
  const to = new URL(home.origin);
  to.pathname = request.nextUrl.pathname;
  to.search = request.nextUrl.search;
  return NextResponse.redirect(to, { status: 307, headers: { "Cache-Control": "no-store" } });
}

function homeAddress(): URL | null {
  try {
    return new URL(process.env.DIADI_APP_URL ?? "");
  } catch {
    return null;
  }
}

/** A page opened or reloaded, not something an open page fetches. */
function opensAPage(request: NextRequest): boolean {
  if (request.method !== "GET" && request.method !== "HEAD") return false;
  const mode = request.headers.get("sec-fetch-mode");
  return !mode || mode === "navigate";
}

/** Whether they are there already. A custom domain's front may pass its own
 * name along and rewrite Host; either one counts, or it would go in circles. */
function isAt(home: URL, request: NextRequest): boolean {
  return [request.headers.get("host"), request.headers.get("x-forwarded-host")].includes(home.host);
}

/**
 * Without an account, calls and notes belong to this browser at this address.
 * A browser that has some and isn't signed in stays, or it would lose them.
 * When that can't be asked, it stays too.
 */
async function madeSomethingHere(request: NextRequest): Promise<NextResponse | null> {
  if (!request.cookies.has(SESSION_COOKIE)) return null;
  try {
    const answer = await fetch(`http://127.0.0.1:${process.env.PORT || 3000}/api/auth/me`, {
      headers: {
        cookie: request.headers.get("cookie") ?? "",
        "user-agent": request.headers.get("user-agent") ?? "",
      },
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    const account = (await answer.json()) as { keeps_here?: boolean };
    if (answer.ok && !account.keeps_here) return null;
    const stay = NextResponse.next();
    for (const cookie of answer.headers.getSetCookie()) stay.headers.append("set-cookie", cookie);
    return stay;
  } catch {
    return NextResponse.next();
  }
}
