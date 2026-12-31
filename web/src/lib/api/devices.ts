/** Where your account is signed in (app/device_routes.py). */
import { apiRequest } from "./client";
import type { SignInResponse } from "./types";

export interface Device {
  id: string;
  /** "Chrome", or null when the browser didn't say. */
  browser: string | null;
  /** "Windows", or null when the browser didn't say. */
  system: string | null;
  last_used_at: string;
  this_device: boolean;
}

interface DevicesResponse {
  devices: Device[];
}

export function getDevices(): Promise<DevicesResponse> {
  return apiRequest<DevicesResponse>("/auth/devices");
}

export function signOutDevice(id: string): Promise<DevicesResponse> {
  return apiRequest<DevicesResponse>(`/auth/devices/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function signOutOtherDevices(): Promise<DevicesResponse> {
  return apiRequest<DevicesResponse>("/auth/devices/sign-out-others", { method: "POST" });
}

/** Email the account's own address a new link, for the steps that need one. */
export function emailMeALink(): Promise<SignInResponse> {
  return apiRequest<SignInResponse>("/auth/confirm", { method: "POST" });
}
