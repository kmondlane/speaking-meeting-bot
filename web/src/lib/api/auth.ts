/**
 * Accounts: sign in with an emailed one-time link (no passwords). Signing in
 * keeps your talks, partners and check-ins on any device.
 */
import { apiRequest } from "./client";
import type {
  AccountRecordingsResponse,
  AccountResponse,
  ClaimResponse,
  LinkPreviewResponse,
  SignInRequest,
  SignInResponse,
} from "./types";

export function requestSignIn(data: SignInRequest): Promise<SignInResponse> {
  return apiRequest<SignInResponse>("/auth/sign-in", { method: "POST", body: data });
}

/** Whose link this is, without using it, so the page can ask first. */
export function previewSignInLink(token: string): Promise<LinkPreviewResponse> {
  return apiRequest<LinkPreviewResponse>("/auth/link", { query: { token } });
}

export function verifySignIn(token: string): Promise<AccountResponse> {
  return apiRequest<AccountResponse>("/auth/verify", { method: "POST", body: { token } });
}

export function getAccount(): Promise<AccountResponse> {
  return apiRequest<AccountResponse>("/auth/me");
}

export function getAccountRecordings(): Promise<AccountRecordingsResponse> {
  return apiRequest<AccountRecordingsResponse>("/auth/me/recordings");
}

export function renameAccount(name: string): Promise<AccountResponse> {
  return apiRequest<AccountResponse>("/auth/me", { method: "PATCH", body: { name } });
}

/** Send a confirmation link to a new address; the account moves once it's opened. */
export function changeEmail(email: string): Promise<SignInResponse> {
  return apiRequest<SignInResponse>("/auth/email", { method: "POST", body: { email } });
}

export function signOut(): Promise<AccountResponse> {
  return apiRequest<AccountResponse>("/auth/sign-out", { method: "POST" });
}

export function deleteAccount(): Promise<void> {
  return apiRequest<void>("/auth/me", { method: "DELETE" });
}

/** The invited partner, signed in, keeps this talk on their account. */
export function claimTalk(talkId: string, inviteToken: string): Promise<ClaimResponse> {
  return apiRequest<ClaimResponse>(`/talks/${encodeURIComponent(talkId)}/claim`, {
    method: "POST",
    body: { invite_token: inviteToken },
  });
}

/** Only an app path, never another site. */
export function safeNext(path: string | null | undefined): string | null {
  if (!path || !path.startsWith("/") || path.startsWith("//") || path.includes("\\")) {
    return null;
  }
  // Browsers drop tabs and line breaks, so "/<tab>/site" would read as "//site".
  if (/[\u0000-\u0020\u007f]/.test(path)) return null;
  const app = "https://app.invalid";
  const url = new URL(path, app);
  // Dots are worked out here, so "/..//site" has become "//site".
  return url.origin === app && !url.pathname.startsWith("//") ? path : null;
}
