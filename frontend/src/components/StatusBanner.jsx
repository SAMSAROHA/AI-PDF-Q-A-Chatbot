import React from "react";
import { Activity, WifiOff } from "lucide-react";

export default function StatusBanner({ health }) {
  const isConnected = health?.connected;
  const isLive = isConnected && health?.mode === "live";

  return (
    <div className="status-group">
      <span className="phase-badge">
        {isLive ? "Live Gemini API" : "Local RAG Engine"}
      </span>
      <span
        className={`status-pill ${
          isLive ? "status-live" : isConnected ? "status-connected" : "status-standalone"
        }`}
        title={
          isConnected
            ? `Vector store: ${health.services?.vector_store} | DB: ${health.services?.database} | Graph: ${health.services?.orchestrator}`
            : "Backend not detected; running offline browser preview with sample PDFs."
        }
      >
        {isConnected ? <Activity size={13} /> : <WifiOff size={13} />}
        {isLive
          ? "Gemini + OpenSearch"
          : isConnected
          ? "FastAPI Connected"
          : "Offline Browser Mode"}
      </span>
    </div>
  );
}
