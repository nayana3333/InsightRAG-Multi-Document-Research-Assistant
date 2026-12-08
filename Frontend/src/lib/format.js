export function formatBytes(bytes) {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function relativeTime(iso) {
  if (!iso) return "";
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const units = [
    [60, "m"],
    [3600, "h"],
    [86400, "d"],
  ];
  let label = `${Math.floor(seconds / 60)}m`;
  for (const [size, suffix] of units) {
    if (seconds >= size) label = `${Math.floor(seconds / size)}${suffix}`;
  }
  return seconds >= 30 * 86400 ? new Date(iso).toLocaleDateString() : `${label} ago`;
}
