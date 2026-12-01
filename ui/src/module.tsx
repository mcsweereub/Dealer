// The hub contract: a hub imports { DealerModule, manifest } and renders the component.
import "./styles.css";
import { useMemo, type CSSProperties } from "react";
import { App } from "./App";
import { ApiContext, createApi } from "./api";
import { hubVars, type ThemePackage } from "./theme";

export interface HubModuleProps {
  /** Base URL of this app's backend, e.g. http://127.0.0.1:51234 ("" = same origin). */
  apiBase: string;
  /** Session token the backend was started with (sent as X-Hub-Token). */
  token?: string;
  /** A theme package chosen by the hub (the shared hub theme). Omitted: Dealer's own look. */
  themePackage?: ThemePackage;
  /** "light" | "dark" without a theme package; follows the OS when both are omitted. */
  theme?: "light" | "dark";
  /** Lets the hub open another app's view, e.g. navigate("otherapp", "/thing/1"). */
  navigate?: (appId: string, path: string) => void;
}

export const manifest = { id: "dealer", name: "Dealer", icon: "plane" } as const;

export function DealerModule({ apiBase, token, themePackage, theme }: HubModuleProps) {
  const api = useMemo(() => createApi(apiBase, token), [apiBase, token]);
  const vars = useMemo<CSSProperties | undefined>(() => (themePackage ? hubVars(themePackage) : undefined), [themePackage]);
  return (
    <ApiContext.Provider value={api}>
      {/* All styles are scoped under .dlr so the module can't restyle the hub. */}
      <div className="dlr" data-theme={themePackage?.mode ?? theme} style={vars}>
        <App />
      </div>
    </ApiContext.Provider>
  );
}
