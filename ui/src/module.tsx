// The hub contract: a hub imports { DealerModule, manifest } and renders the component.
import "./styles.css";
import { useMemo } from "react";
import { App } from "./App";
import { ApiContext, createApi } from "./api";

export interface HubModuleProps {
  /** Base URL of this app's backend, e.g. http://127.0.0.1:51234 ("" = same origin). */
  apiBase: string;
  /** Session token the backend was started with (sent as X-Hub-Token). */
  token?: string;
  /** "light" | "dark"; follows the OS when omitted. */
  theme?: "light" | "dark";
  /** Lets the hub open another app's view, e.g. navigate("otherapp", "/thing/1"). */
  navigate?: (appId: string, path: string) => void;
}

export const manifest = { id: "dealer", name: "Dealer", icon: "plane" } as const;

export function DealerModule({ apiBase, token, theme }: HubModuleProps) {
  const api = useMemo(() => createApi(apiBase, token), [apiBase, token]);
  return (
    <ApiContext.Provider value={api}>
      {/* All styles are scoped under .dlr so the module can't restyle the hub. */}
      <div className="dlr" data-theme={theme}>
        <App />
      </div>
    </ApiContext.Provider>
  );
}
