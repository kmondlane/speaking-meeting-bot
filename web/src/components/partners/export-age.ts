/** How old a chat that came from an export is, in dates. */
export function exportAge(exportedAt: string, newestAt: string | null): string {
  const added = `Export added ${day(exportedAt)}.`;
  return newestAt ? `${added} Messages up to ${day(newestAt)}.` : added;
}

function day(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}
