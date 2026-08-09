import { useEffect, useState } from "react";
import { LoaderCircle } from "lucide-react";

// An awake backend answers well within this time, so the notice doesn't flash on every visit.
export const WAKING_NOTICE_DELAY_MS = 1500;

export function BackendWakingBanner() {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setVisible(true), WAKING_NOTICE_DELAY_MS);
    return () => clearTimeout(timer);
  }, []);

  return (
    <div role="status">
      {visible && (
        <div className="bg-primary/15 text-primary flex items-center justify-center gap-2 px-4 py-2 text-center text-xs">
          <LoaderCircle className="size-3.5 shrink-0 animate-spin" />
          Waking up the server — it sleeps when nobody is using it. This can take up to a minute.
        </div>
      )}
    </div>
  );
}
