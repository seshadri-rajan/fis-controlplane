import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router";

import App from "./App";
import { AuthProvider } from "./features/auth/AuthProvider";
import { removeLegacyMockWorker } from "./lib/api/removeLegacyMockWorker";
import "./index.css";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});

const root = createRoot(document.getElementById("root")!);

async function start() {
  if ("serviceWorker" in navigator) {
    if (await removeLegacyMockWorker(navigator.serviceWorker, window.location.origin)) {
      window.location.reload();
      return;
    }
  }
  root.render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}

void start().catch((error: unknown) => {
  console.error("Application startup failed", error);
  root.render(<p role="alert">Could not remove the old mock service worker. Check the browser console.</p>);
});
