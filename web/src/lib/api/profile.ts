/**
 * Your profile, counted from your talks, and your settings.
 */
import { apiRequest } from "./client";
import type { Preferences, Profile } from "./types";

export function getProfile(): Promise<Profile> {
  return apiRequest<Profile>("/me/profile");
}

export function getPreferences(): Promise<Preferences> {
  return apiRequest<Preferences>("/me/preferences");
}

export function savePreferences(preferences: Preferences): Promise<Preferences> {
  return apiRequest<Preferences>("/me/preferences", { method: "PUT", body: preferences });
}
