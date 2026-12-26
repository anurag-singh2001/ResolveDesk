import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { AuthProvider } from "./auth/session";
import { ThemeProvider } from "./components/theme";
import "./index.css";

// Accessibility check for the browser console (S25.0): await __axeCheck(). Not in the build.
if (import.meta.env.DEV) void import("./lib/axeCheck").then((m) => m.installAxeCheck());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </ThemeProvider>
  </StrictMode>,
);
