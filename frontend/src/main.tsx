import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "@/styles/fonts";
import "@/styles/globals.css";
import { App } from "@/app/App";
import { watchOverflow } from "@/app/devOverflow";
import { initA11y } from "@/lib/a11y";
import { registerServiceWorker } from "@/lib/pwa";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

// Accessibility mode (larger text, slower voice): the saved choice, before the first render.
initA11y();

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

watchOverflow();

// The installable app's offline shell (public/sw.js). Production builds only, so
// development never runs on kept files.
if (import.meta.env.PROD && "serviceWorker" in navigator) registerServiceWorker();
