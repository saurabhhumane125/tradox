"use client";

import { RefreshCw } from "lucide-react";

export default function RefreshButton({ fetching, onRefresh }: { fetching: boolean; onRefresh: () => void }) {
  return <button className="btn-ghost" disabled={fetching} onClick={onRefresh}>
    <RefreshCw size={13} className={fetching ? "is-spinning" : undefined} aria-hidden="true" />
    {fetching ? "Refreshing" : "Refresh"}
  </button>;
}
