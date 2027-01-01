import React, { useCallback, useEffect, useState } from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatWindow from "./components/ChatWindow.jsx";
import {
  checkHealth,
  deleteConversation,
  deleteDocument,
  getConversationDetail,
  getConversations,
  getDocuments,
  sendChatMessage,
  uploadDocument,
} from "./api/client.js";

export default function App() {
  const [health, setHealth] = useState({ connected: false, mode: "standalone-demo" });
  const [documents, setDocuments] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [activeTitle, setActiveTitle] = useState("");
  const [messages, setMessages] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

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

  const handleDeleteDoc = async (docId) => {
    setError("");
    try {
      await deleteDocument(docId, health.connected);
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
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
    const optimisticId = `temp-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: optimisticId, role: "user", content: text, citations: [] },
    ]);

    try {
      const resp = await sendChatMessage(
        {
          conversationId: activeConversationId,
          message: text,
          documentIds: selectedDocIds,
        },
        health.connected
      );
      setActiveConversationId(resp.conversation_id);
      setActiveTitle(resp.title);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== optimisticId),
        resp.user_message,
        resp.assistant_message,
      ]);
      await refreshConversations(health.connected);
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== optimisticId));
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
        onDeleteDoc={handleDeleteDoc}
        uploading={uploading}
        conversations={conversations}
        activeConversationId={activeConversationId}
        onSelectConversation={handleSelectConversation}
        onNewChat={handleNewChat}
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
          onSendMessage={handleSendMessage}
        />
      </div>
    </div>
  );
}
