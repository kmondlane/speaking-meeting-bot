import { FileAudio, FileImage, FileText } from "lucide-react";
import type { TalkFileKind } from "@/lib/api/types";

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function KindIcon({ kind }: { kind: TalkFileKind }) {
  const className = "h-4 w-4 shrink-0 text-muted-foreground";
  if (kind === "audio") return <FileAudio className={className} aria-hidden="true" />;
  if (kind === "image") return <FileImage className={className} aria-hidden="true" />;
  return <FileText className={className} aria-hidden="true" />;
}

/** Hand a file to the browser to save or open. */
export function download(url: string, name: string): void {
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
}
