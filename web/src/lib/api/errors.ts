import { ApiError } from "./client";

export interface ParsedError {
  /** A sentence a person can read. */
  message: string;
  /** True when trying again might work (network trouble, server errors). */
  isRecoverable: boolean;
  status?: number;
}

/** Turn anything thrown by an API call into a readable message. */
export function parseError(error: unknown): ParsedError {
  if (error instanceof ApiError) {
    if (error.isNetworkError) {
      return { message: error.message, isRecoverable: true, status: 0 };
    }
    if (error.status === 404) {
      return { message: "We couldn't find that talk.", isRecoverable: false, status: 404 };
    }
    if (error.status === 401 || error.status === 403) {
      return {
        message: "Your session isn't recognised. Refresh the page and try again.",
        isRecoverable: true,
        status: error.status,
      };
    }
    return {
      message: error.message,
      isRecoverable: error.status >= 500 || error.status === 408 || error.status === 429,
      status: error.status,
    };
  }
  if (error instanceof Error) return { message: error.message, isRecoverable: true };
  return { message: "Something went wrong.", isRecoverable: true };
}

/** React Query retry rule: retry network and server errors, never client errors. */
export function shouldRetryQuery(failureCount: number, error: unknown, maxRetries = 3): boolean {
  if (failureCount >= maxRetries) return false;
  return parseError(error).isRecoverable;
}

/** Log an error with context for debugging. */
export function logError(error: unknown, context: Record<string, unknown> = {}): void {
  const parsed = parseError(error);
  console.error("[Diadi]", parsed.message, { ...context, status: parsed.status, error });
}
