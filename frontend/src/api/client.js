const SEED_DOCS = [
  {
    id: "demo-ml-notes",
    filename: "Machine_Learning_Notes.pdf",
    page_count: 14,
    chunk_count: 28,
    file_size_bytes: 412800,
    created_at: new Date(Date.now() - 1000 * 60 * 60 * 4).toISOString(),
  },
  {
    id: "demo-ds-notes",
    filename: "Distributed_Systems_Summary.pdf",
    page_count: 9,
    chunk_count: 19,
    file_size_bytes: 289400,
    created_at: new Date(Date.now() - 1000 * 60 * 60 * 2).toISOString(),
  },
];

const SEED_CITATIONS = [
  {
    doc_id: "demo-ml-notes",
    filename: "Machine_Learning_Notes.pdf",
    page: 3,
    chunk_index: 5,
    score: 0.91,
    snippet:
      "Gradient descent iteratively updates model parameters in the opposite direction of the loss function gradient. The learning rate controls step size: too high causes divergence, while too low slows convergence.",
  },
  {
    doc_id: "demo-ds-notes",
    filename: "Distributed_Systems_Summary.pdf",
    page: 2,
    chunk_index: 4,
    score: 0.84,
    snippet:
      "The CAP theorem states that a distributed store can simultaneously guarantee at most two of Consistency, Availability, and Partition Tolerance. Strong consistency prioritizes freshness; eventual consistency prioritizes availability and low latency.",
  },
];

const SEED_CONVERSATIONS = [
  {
    id: "demo-conv-1",
    title: "Gradient descent & CAP notes",
    created_at: new Date(Date.now() - 1000 * 60 * 45).toISOString(),
    updated_at: new Date(Date.now() - 1000 * 60 * 30).toISOString(),
    messages: [
      {
        id: "demo-msg-1",
        role: "user",
        content: "Summarize how gradient descent works from my ML study notes.",
        citations: [],
        created_at: new Date(Date.now() - 1000 * 60 * 32).toISOString(),
      },
      {
        id: "demo-msg-2",
        role: "assistant",
        content:
          "Gradient descent is a first-order optimization algorithm that updates model parameters opposite the loss function's gradient. The learning rate controls step size — a value that is too large risks divergence, while a value that is too small slows convergence [Machine_Learning_Notes.pdf, p. 3].\n\n(Standalone Visual Demo — connect the FastAPI backend to run the live LangGraph + OpenSearch pipeline.)",
        citations: [SEED_CITATIONS[0]],
        created_at: new Date(Date.now() - 1000 * 60 * 30).toISOString(),
      },
    ],
  },
];

let localDocs = [...SEED_DOCS];
let localConvs = JSON.parse(JSON.stringify(SEED_CONVERSATIONS));

function makeId(prefix) {
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

async function fetchJson(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

export async function checkHealth() {
  try {
    const data = await fetchJson("/health");
    return { connected: true, mode: data.mode, services: data.services };
  } catch {
    return {
      connected: false,
      mode: "standalone-demo",
      services: {
        database: "browser-memory",
        vector_store: "sample-chunks",
        llm: "visual-demo",
        orchestrator: "simulated",
      },
    };
  }
}

export async function getDocuments(connected) {
  if (!connected) return [...localDocs];
  return fetchJson("/api/documents");
}

export async function uploadDocument(file, connected) {
  if (!connected) {
    const doc = {
      id: makeId("demo-doc"),
      filename: file.name,
      page_count: Math.max(1, Math.round(file.size / 30000)),
      chunk_count: Math.max(2, Math.round(file.size / 12000)),
      file_size_bytes: file.size,
      created_at: new Date().toISOString(),
    };
    localDocs = [doc, ...localDocs];
    return doc;
  }

  const formData = new FormData();
  formData.append("file", file);
  return fetchJson("/api/documents/upload", {
    method: "POST",
    body: formData,
  });
}

export async function deleteDocument(docId, connected) {
  if (!connected) {
    localDocs = localDocs.filter((d) => d.id !== docId);
    return;
  }
  await fetchJson(`/api/documents/${docId}`, { method: "DELETE" });
}

export async function getConversations(connected) {
  if (!connected) {
    return localConvs.map((c) => ({
      id: c.id,
      title: c.title,
      created_at: c.created_at,
      updated_at: c.updated_at,
      message_count: c.messages.length,
    }));
  }
  return fetchJson("/api/conversations");
}

export async function getConversationDetail(convId, connected) {
  if (!connected) {
    const found = localConvs.find((c) => c.id === convId);
    if (!found) throw new Error("Conversation not found");
    return JSON.parse(JSON.stringify(found));
  }
  return fetchJson(`/api/conversations/${convId}`);
}

export async function deleteConversation(convId, connected) {
  if (!connected) {
    localConvs = localConvs.filter((c) => c.id !== convId);
    return;
  }
  await fetchJson(`/api/conversations/${convId}`, { method: "DELETE" });
}

export async function sendChatMessage({ conversationId, message, documentIds }, connected) {
  if (!connected) {
    let conv = localConvs.find((c) => c.id === conversationId);
    if (!conv) {
      const title = message.length > 44 ? `${message.slice(0, 41)}...` : message;
      conv = {
        id: makeId("demo-conv"),
        title,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        messages: [],
      };
      localConvs = [conv, ...localConvs];
    }

    const userMessage = {
      id: makeId("demo-msg"),
      role: "user",
      content: message,
      citations: [],
      created_at: new Date().toISOString(),
    };

    const q = message.toLowerCase();
    let matched = SEED_CITATIONS;
    if (documentIds && documentIds.length > 0) {
      const filtered = SEED_CITATIONS.filter((c) => documentIds.includes(c.doc_id));
      if (filtered.length > 0) matched = filtered;
    } else if (q.includes("gradient") || q.includes("ml") || q.includes("learning")) {
      matched = [SEED_CITATIONS[0]];
    } else if (q.includes("cap") || q.includes("consistency") || q.includes("distributed")) {
      matched = [SEED_CITATIONS[1]];
    }

    const assistantMessage = {
      id: makeId("demo-msg"),
      role: "assistant",
      content:
        `Here is a grounded preview answer for "${message}" based on your active study documents:\n\n` +
        matched.map((c) => `- ${c.snippet} [${c.filename}, p. ${c.page}]`).join("\n") +
        `\n\n(Standalone Visual Demo — start the FastAPI backend to execute real PDF chunking, LangGraph orchestration, and Gemini/OpenSearch integration.)`,
      citations: matched,
      created_at: new Date().toISOString(),
    };

    conv.messages.push(userMessage, assistantMessage);
    conv.updated_at = new Date().toISOString();

    return {
      conversation_id: conv.id,
      title: conv.title,
      user_message: userMessage,
      assistant_message: assistantMessage,
    };
  }

  return fetchJson("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      conversation_id: conversationId || null,
      message,
      document_ids: documentIds?.length ? documentIds : null,
    }),
  });
}
