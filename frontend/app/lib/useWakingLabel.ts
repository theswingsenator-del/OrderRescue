import { useEffect, useState } from "react";

/**
 * Render's free tier sleeps when idle — the first request after a quiet
 * period can take close to a minute. While `loading` is true, this swaps
 * the label from "Loading..." to a wake-up message after a few seconds so
 * a slow cold start doesn't look like the page is stuck.
 */
export function useWakingLabel(loading: boolean, delayMs = 4000): string {
  const [label, setLabel] = useState("Loading...");

  useEffect(() => {
    if (!loading) {
      setLabel("Loading...");
      return;
    }
    const t = setTimeout(
      () => setLabel("Waking up the server — first load can take about a minute..."),
      delayMs
    );
    return () => clearTimeout(t);
  }, [loading, delayMs]);

  return label;
}
