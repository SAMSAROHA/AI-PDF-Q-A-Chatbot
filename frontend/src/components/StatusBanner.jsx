import React from "react";
import { Activity, WifiOff } from "lucide-react";

export default function StatusBanner({ health }) {
  const isConnected = health?.connected;
  const isLive = isConnected && health?.mode === "live";

  return (
    <div className="status-group">
      <span className="phase-badge">Phase 1 · Demo RAG</span>
      <span
        className={`status-pill ${
          isLive ? "status-live" : isConnected ? "status-connected" : "status-standalone"
        }`}
        title={
          isConnected
            ? `Vector store: ${health.services?.vector_store} | DB: ${health.services?.database}`
            : "Backend not detected; showing sample study notes and simulated RAG responses."
        }
      >
        {isConnected ? <Activity size={13} /> : <WifiOff size={13} />}
        {isLive
          ? "Live Gemini + OpenSearch"
          : isConnected
          ? "Connected to FastAPI"
          : "Standalone Visual Demo"}
      </span>
    </div>
  );
}
