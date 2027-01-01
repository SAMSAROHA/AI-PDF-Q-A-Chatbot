import React, { useRef, useState } from "react";
import {
  BookOpen,
  CheckSquare,
  FileText,
  MessageSquare,
  Plus,
  Square,
  Trash2,
  Upload,
} from "lucide-react";

function formatBytes(bytes) {
  if (!bytes) return "0 KB";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function Sidebar({
  documents,
  selectedDocIds,
  onToggleDocFilter,
  onUploadPdf,
  onDeleteDoc,
  uploading,
  conversations,
  activeConversationId,
  onSelectConversation,
  onNewChat,
  onDeleteConversation,
}) {
  const fileInputRef = useRef(null);
  const [dragging, setDragging] = useState(false);

  const handleFiles = (files) => {
    const file = files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      alert("Please upload a PDF file.");
      return;
    }
    onUploadPdf(file);
  };

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon">
          <BookOpen size={18} />
        </div>
        <div>
          <h1>StudyRAG</h1>
          <p>PDF Knowledge Assistant</p>
        </div>
      </div>

      <button className="new-chat-btn" onClick={onNewChat}>
        <Plus size={16} />
        New Chat
      </button>

      <div className="sidebar-section">
        <div className="section-header">
          <span>PDF Documents</span>
          <span className="count-badge">{documents.length}</span>
        </div>

        <div
          className={`upload-zone ${dragging ? "dragging" : ""}`}
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFiles(e.dataTransfer.files);
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            hidden
            onChange={(e) => {
              handleFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <Upload size={16} />
          <span>{uploading ? "Indexing PDF..." : "Drop PDF or click to upload"}</span>
        </div>

        <div className="list-scroll doc-list">
          {documents.length === 0 ? (
            <p className="empty-hint">No PDFs uploaded yet.</p>
          ) : (
            documents.map((doc) => {
              const checked = selectedDocIds.includes(doc.id);
              return (
                <div key={doc.id} className={`doc-item ${checked ? "selected" : ""}`}>
                  <button
                    className="doc-check"
                    onClick={() => onToggleDocFilter(doc.id)}
                    title={checked ? "Remove from filter" : "Filter chat to this PDF"}
                  >
                    {checked ? <CheckSquare size={15} /> : <Square size={15} />}
                  </button>
                  <div className="doc-meta" onClick={() => onToggleDocFilter(doc.id)}>
                    <div className="doc-name" title={doc.filename}>
                      <FileText size={13} />
                      <span>{doc.filename}</span>
                    </div>
                    <div className="doc-stats">
                      {doc.page_count}p · {doc.chunk_count} chunks · {formatBytes(doc.file_size_bytes)}
                    </div>
                  </div>
                  <button
                    className="icon-btn danger"
                    onClick={() => onDeleteDoc(doc.id)}
                    title="Delete document"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>

      <div className="sidebar-section history-section">
        <div className="section-header">
          <span>Chat History</span>
          <span className="count-badge">{conversations.length}</span>
        </div>

        <div className="list-scroll">
          {conversations.length === 0 ? (
            <p className="empty-hint">Your conversations will appear here.</p>
          ) : (
            conversations.map((conv) => (
              <div
                key={conv.id}
                className={`history-item ${conv.id === activeConversationId ? "active" : ""}`}
                onClick={() => onSelectConversation(conv.id)}
              >
                <MessageSquare size={14} className="history-icon" />
                <div className="history-meta">
                  <span className="history-title">{conv.title}</span>
                  <span className="history-sub">{conv.message_count || 0} msgs</span>
                </div>
                <button
                  className="icon-btn danger"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteConversation(conv.id);
                  }}
                  title="Delete conversation"
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </aside>
  );
}
