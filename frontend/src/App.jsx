import React, { useCallback, useEffect, useState } from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatWindow from "./components/ChatWindow.jsx";
import ChunkInspectorModal from "./components/ChunkInspectorModal.jsx";
import {
  checkHealth,
  deleteConversation,
  deleteDocument,
  exportConversationMarkdown,
  getConversationDetail,
  getConversations,
  getDocumentChunks,
  getDocuments,
  renameConversation,
  streamChatMessage,
  uploadDocument,
} from "./api/client.js";

export default function App() {
  const [theme, setTheme] = useState(() => localStorage.getItem("studyrag-theme") || "light");
  const [health, setHealth] = useState({ connected: false, mode: "offline-browser" });
  const [documents, setDocuments] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [activeTitle, setActiveTitle] = useState("");
  const [messages, setMessages] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [inspectedDoc, setInspectedDoc] = useState(null);
  const [inspectedChunks, setInspectedChunks] = useState([]);
  const [chunksLoading, setChunksLoading] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("studyrag-theme", theme);
  }, [theme]);

  const bootstrap = useCallback(async () => {
    const status = await checkHealth();
    setHealth(status);
    const [docs, convs] = await Promise.all([
      getDocuments(status.connected),
      getConversations(status.connected),
    ]);
    setDocuments(docs);
    setConversations(convs);

    if (convs.length > 0) {
      const detail = await getConversationDetail(convs[0].id, status.connected);
      setActiveConversationId(detail.id);
      setActiveTitle(detail.title);
      setMessages(detail.messages || []);
    }
  }, []);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const refreshConversations = async (connected) => {
    const convs = await getConversations(connected);
    setConversations(convs);
  };

  const handleUploadPdf = async (file) => {
    setError("");
    setUploading(true);
    try {
      const doc = await uploadDocument(file, health.connected);
      setDocuments((prev) => [doc, ...prev]);
    } catch (err) {
      setError(err.message || "Failed to upload PDF.");
    } finally {
      setUploading(false);
    }
  };

  const handleInspectDoc = async (doc) => {
    setInspectedDoc(doc);
    setInspectedChunks([]);
    setChunksLoading(true);
    try {
      const chunks = await getDocumentChunks(doc.id, health.connected);
      setInspectedChunks(chunks);
    } catch (err) {
      setError(err.message || "Failed to load document chunks.");
    } finally {
      setChunksLoading(false);
    }
  };

  const handleDeleteDoc = async (docId) => {
    setError("");
    try {
      await deleteDocument(docId, health.connected);
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
      if (inspectedDoc?.id === docId) setInspectedDoc(null);
    } catch (err) {
      setError(err.message || "Failed to delete document.");
    }
  };

  const handleToggleDocFilter = (docId) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const handleSelectConversation = async (convId) => {
    setError("");
    try {
      const detail = await getConversationDetail(convId, health.connected);
      setActiveConversationId(detail.id);
      setActiveTitle(detail.title);
      setMessages(detail.messages || []);
    } catch (err) {
      setError(err.message || "Failed to load conversation.");
    }
  };

  const handleRenameConversation = async (convId, newTitle) => {
    setError("");
    try {
      const updated = await renameConversation(convId, newTitle, health.connected);
      setConversations((prev) => prev.map((c) => (c.id === convId ? updated : c)));
      if (activeConversationId === convId) setActiveTitle(updated.title);
    } catch (err) {
      setError(err.message || "Failed to rename conversation.");
    }
  };

  const handleExportConversation = async () => {
    if (!activeConversationId) return;
    setError("");
    try {
      const { filename, content } = await exportConversationMarkdown(
        activeConversationId,
        health.connected
      );
      const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message || "Failed to export conversation.");
    }
  };

  const handleNewChat = () => {
    setActiveConversationId(null);
    setActiveTitle("New Study Session");
    setMessages([]);
    setError("");
  };

  const handleDeleteConversation = async (convId) => {
    setError("");
    try {
      await deleteConversation(convId, health.connected);
      setConversations((prev) => prev.filter((c) => c.id !== convId));
      if (activeConversationId === convId) {
        handleNewChat();
      }
    } catch (err) {
      setError(err.message || "Failed to delete conversation.");
    }
  };

  const handleSendMessage = async (text) => {
    setError("");
    setLoading(true);
    const tempUserId = `temp-u-${Date.now()}`;
    const tempBotId = `temp-b-${Date.now()}`;

    setMessages((prev) => [
      ...prev,
      { id: tempUserId, role: "user", content: text, citations: [], pipeline_steps: [] },
    ]);

    try {
      await streamChatMessage(
        {
          conversationId: activeConversationId,
          message: text,
          documentIds: selectedDocIds,
        },
        health.connected,
        {
          onMeta: (meta) => {
            setActiveConversationId(meta.conversation_id);
            setActiveTitle(meta.title);
            setMessages((prev) => [
              ...prev.filter((m) => m.id !== tempUserId),
              meta.user_message,
              {
                id: tempBotId,
                role: "assistant",
                content: "",
                citations: meta.citations || [],
                pipeline_steps: meta.pipeline_steps || [],
                streaming: true,
              },
            ]);
          },
          onToken: (token) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempBotId ? { ...m, content: m.content + token } : m))
            );
          },
          onDone: (done) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId ? { ...done.assistant_message, streaming: false } : m
              )
            );
          },
        }
      );
      await refreshConversations(health.connected);
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempUserId && m.id !== tempBotId));
      setError(err.message || "Failed to send message.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app-shell">
      <Sidebar
        documents={documents}
        selectedDocIds={selectedDocIds}
        onToggleDocFilter={handleToggleDocFilter}
        onUploadPdf={handleUploadPdf}
        onInspectDoc={handleInspectDoc}
        onDeleteDoc={handleDeleteDoc}
        uploading={uploading}
        conversations={conversations}
        activeConversationId={activeConversationId}
        onSelectConversation={handleSelectConversation}
        onNewChat={handleNewChat}
        onRenameConversation={handleRenameConversation}
        onDeleteConversation={handleDeleteConversation}
      />

      <div className="content-col">
        {error && (
          <div className="error-toast">
            <span>{error}</span>
            <button onClick={() => setError("")}>Dismiss</button>
          </div>
        )}
        <ChatWindow
          health={health}
          title={activeTitle}
          messages={messages}
          loading={loading}
          selectedDocCount={selectedDocIds.length}
          hasActiveConversation={Boolean(activeConversationId)}
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          onExportConversation={handleExportConversation}
          onSendMessage={handleSendMessage}
        />
      </div>

      <ChunkInspectorModal
        doc={inspectedDoc}
        chunks={inspectedChunks}
        loading={chunksLoading}
        onClose={() => setInspectedDoc(null)}
      />
    </div>
  );
}
