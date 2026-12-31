/** The gaps a message leaves for you to fill in, as Diadi writes them: "[day]",
 * "[yes or no]". */
export function gapsIn(text: string): string[] {
  return text.match(/\[[^[\]\n]{1,60}\]/g) ?? [];
}
