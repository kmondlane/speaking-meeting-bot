/**
 * Being signed out, on the page's side.
 *
 * The server says so on whatever answer comes next (SIGNED_OUT_HEADER in
 * app/middleware.py), and SignInGate goes to the sign-in page.
 */
export const SIGNED_OUT_HEADER = "X-Diadi-Signed-Out";
export const SIGNED_OUT_EVENT = "diadi:signed-out";

const NO_ACCOUNT = "diadi-no-account";

/** Sign in, then come back to the page that is open now. */
export function signInHere(): string {
  const { pathname, search, hash } = window.location;
  return `/sign-in?next=${encodeURIComponent(pathname + search + hash)}`;
}

/** Whether this browser chose to go on without an account. */
export function goesWithoutAccount(): boolean {
  try {
    return localStorage.getItem(NO_ACCOUNT) === "1";
  } catch {
    return false;
  }
}

export function setGoesWithoutAccount(on: boolean): void {
  try {
    if (on) localStorage.setItem(NO_ACCOUNT, "1");
    else localStorage.removeItem(NO_ACCOUNT);
  } catch {
    // Storage is off: they are asked again next time.
  }
}
