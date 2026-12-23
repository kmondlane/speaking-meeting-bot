/** What the server calls a creator who gave no name (app/diadi_access.py UNNAMED), now and before. */
const UNNAMED = ["The other person", "Your partner"];

/** The name they gave, or undefined if they gave none. */
export function givenName(name: string | null | undefined): string | undefined {
  return name && !UNNAMED.includes(name) ? name : undefined;
}
