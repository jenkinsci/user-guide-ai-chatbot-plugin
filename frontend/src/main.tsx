import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.tsx";
import { ColorModeProvider } from "./theme/ThemeContext.tsx";
import { resolveChatbotRoot } from "./mount.ts";

createRoot(resolveChatbotRoot()).render(
  <StrictMode>
    <ColorModeProvider>
      <App />
    </ColorModeProvider>
  </StrictMode>,
);
