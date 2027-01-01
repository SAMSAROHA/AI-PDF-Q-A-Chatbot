import React, { useEffect, useRef, useState } from "react";
import {
  Bot,
  ChevronDown,
  ChevronUp,
  Download,
  FileText,
  GitBranch,
  Moon,
  Send,
  Sparkles,
  Sun,
  User,
} from "lucide-react";
import StatusBanner from "./StatusBanner.jsx";

const STARTER_PROMPTS = [
  "Summarize the key concepts from my study notes",
  "Explain how gradient descent works in the uploaded notes",
  "Compare consistency models from the distributed systems PDF",
];

function renderInline(text, keyPrefix) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={`${keyPrefix}-${idx}`}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={`${keyPrefix}-${idx}`}>{part.slice(1, -1)}</code>;
    }
    return <React.Fragment key={`${keyPrefix}-${idx}`}>{part}</React.Fragment>;
  });
}

function renderFormattedContent(text) {
  if (!text) return null;
  const lines = text.split("\n");
  const blocks = [];
  let listItems = [];

  const flushList = (key) => {
    if (listItems.length > 0) {
      blocks.push(<ul key={`ul-${key}`}>{listItems}</ul>);
      listItems = [];
    }
  };

  lines.forEach((line, i) => {
    const trimmed = line.trim();
    if (trimmed.startsWith("- ")) {
      listItems.push(<li key={`li-${i}`}>{renderInline(trimmed.slice(2), `li-${i}`)}</li>);
    } else if (!trimmed) {
      flushList(i);
    } else {
      flushList(i);
      blocks.push(<p key={`p-${i}`}>{renderInline(line, `p-${i}`)}</p>);
    }
  });
  flushList("end");
  return blocks;
}

function CitationChip({ citation }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <div className="citation-card">
      <button className="citation-toggle" onClick={() => setExpanded((v) => !v)}>
        <FileText size={13} />
        <span className="citation-file">{citation.filename}</span>
        <span className="citation-page">p. {citation.page}</span>
        <span className="citation-score">{Math.round((citation.score || 0) * 100)}%</span>
        {expanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
      </button>
      {expanded && <p className="citation-snippet">{citation.snippet}</p>}
    </div>
  );
}

export default function ChatWindow({
  health,
  title,
  messages,
  loading,
  selectedDocCount,
  hasActiveConversation,
  theme,
  onToggleTheme,
  onExportConversation,
  onSendMessage,
}) {
  const [input, setInput] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const submit = (text) => {
    const trimmed = (text ?? input).trim();
    if (!trimmed || loading) return;
    onSendMessage(trimmed);
    setInput("");
  };

  return (
    <main className="chat-main">
      <header className="chat-header">
        <div className="header-left">
          <h2>{title || "New Study Session"}</h2>
          <p className="header-sub">
            {selectedDocCount > 0
              ? `Searching ${selectedDocCount} selected PDF${selectedDocCount > 1 ? "s" : ""}`
              : "Searching all uploaded PDFs via LangGraph + hybrid RRF"}
          </p>
        </div>
        <div className="header-actions">
          <StatusBanner health={health} />
          <button
            className="header-btn"
            disabled={!hasActiveConversation}
            onClick={onExportConversation}
            title="Export conversation as Markdown"
          >
            <Download size={14} />
            <span>Export</span>
          </button>
          <button
            className="header-btn icon-only"
            onClick={onToggleTheme}
            title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
          >
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          </button>
        </div>
      </header>

      <div className="messages-area">
        {messages.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">
              <Sparkles size={26} />
            </div>
            <h3>Ask questions about your PDFs</h3>
            <p>
              Upload study notes or technical documents in the sidebar. Every answer runs through
              a conditional LangGraph pipeline and cites exact PDF pages.
            </p>
            <div className="starter-grid">
              {STARTER_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  className="starter-card"
                  onClick={() => submit(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="message-list">
            {messages.map((msg) => (
              <div key={msg.id} className={`message-row ${msg.role}`}>
                <div className="avatar">
                  {msg.role === "user" ? <User size={16} /> : <Bot size={16} />}
                </div>
                <div className="bubble">
                  <div className="bubble-text">
                    {msg.role === "assistant"
                      ? renderFormattedContent(msg.content) || (msg.streaming ? null : "...")
                      : msg.content}
                    {msg.streaming && <span className="stream-cursor" />}
                  </div>

                  {msg.role === "assistant" && msg.pipeline_steps?.length > 0 && (
                    <div className="trace-bar">
                      <GitBranch size={11} />
                      <span>{msg.pipeline_steps.join(" → ")}</span>
                    </div>
                  )}

                  {msg.citations && msg.citations.length > 0 && (
                    <div className="citations-wrap">
                      <span className="citations-label">Sources</span>
                      <div className="citations-list">
                        {msg.citations.map((cit, i) => (
                          <CitationChip
                            key={`${cit.doc_id}-${cit.chunk_index}-${i}`}
                            citation={cit}
                          />
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {loading && !messages.some((m) => m.streaming) && (
              <div className="message-row assistant">
                <div className="avatar">
                  <Bot size={16} />
                </div>
                <div className="bubble typing">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>
        )}
      </div>

      <footer className="composer-bar">
        <div className="composer-box">
          <textarea
            rows={1}
            placeholder="Ask a question about your uploaded PDFs... (Enter to send, Shift+Enter for newline)"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
          />
          <button
            className="send-btn"
            disabled={!input.trim() || loading}
            onClick={() => submit()}
            title="Send message"
          >
            <Send size={16} />
          </button>
        </div>
      </footer>
    </main>
  );
}
