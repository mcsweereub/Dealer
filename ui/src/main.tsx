// Standalone entry: the desktop launcher opens  <ui>/#api=<base>&token=<token>.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { DealerModule } from "./module";

const hash = new URLSearchParams(window.location.hash.slice(1));
const apiBase = hash.get("api") ?? ""; // "" = same origin (built app, or the Vite dev proxy)
const token = hash.get("token") ?? undefined;
// Don't leave the token in the address bar / history.
history.replaceState(null, "", window.location.pathname + window.location.search);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <DealerModule apiBase={apiBase} token={token} />
  </StrictMode>,
);
