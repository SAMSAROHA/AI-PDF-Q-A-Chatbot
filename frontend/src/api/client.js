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

const SEED_CHUNKS = {
  "demo-ml-notes": [
    {
      id: "demo-chunk-ml-0",
      page: 1,
      chunk_index: 0,
      text: "Supervised learning maps input features to labeled targets using loss minimization over a training dataset.",
    },
    {
      id: "demo-chunk-ml-1",
      page: 3,
      chunk_index: 1,
      text: "Gradient descent iteratively updates model parameters in the opposite direction of the loss function gradient. The learning rate controls step size: too high causes divergence, while too low slows convergence.",
    },
    {
      id: "demo-chunk-ml-2",
      page: 6,
      chunk_index: 2,
      text: "Regularization techniques such as L2 weight decay and dropout reduce overfitting by constraining model complexity.",
    },
  ],
  "demo-ds-notes": [
    {
      id: "demo-chunk-ds-0",
      page: 1,
      chunk_index: 0,
      text: "Distributed consensus protocols such as Raft and Paxos coordinate state replication across fault-prone nodes.",
    },
    {
      id: "demo-chunk-ds-1",
      page: 2,
      chunk_index: 1,
      text: "The CAP theorem states that a distributed store can simultaneously guarantee at most two of Consistency, Availability, and Partition Tolerance. Strong consistency prioritizes freshness; eventual consistency prioritizes availability and low latency.",
    },
  ],
};

const SEED_CITATIONS = [
  {
    doc_id: "demo-ml-notes",
    filename: "Machine_Learning_Notes.pdf",
    page: 3,
    chunk_index: 1,
    score: 0.91,
    snippet: SEED_CHUNKS["demo-ml-notes"][1].text,
  },
  {
    doc_id: "demo-ds-notes",
    filename: "Distributed_Systems_Summary.pdf",
    page: 2,
    chunk_index: 1,
    score: 0.84,
    snippet: SEED_CHUNKS["demo-ds-notes"][1].text,
  },
];

const DEFAULT_STEPS = ["rewrite_query", "retrieve", "grade_documents", "build_context", "generate"];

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
        pipeline_steps: [],
        created_at: new Date(Date.now() - 1000 * 60 * 32).toISOString(),
      },
      {
        id: "demo-msg-2",
        role: "assistant",
        content:
          "Gradient descent is a first-order optimization algorithm that updates model parameters opposite the loss function's gradient. The learning rate controls step size — a value that is too large risks divergence, while a value that is too small slows convergence [Machine_Learning_Notes.pdf, p. 3].",
        citations: [SEED_CITATIONS[0]],
        pipeline_steps: DEFAULT_STEPS,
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
      mode: "offline-browser",
      services: {
        database: "browser-memory",
        vector_store: "sample-hybrid-rrf",
        llm: "local-extractive",
        orchestrator: "langgraph-simulated",
      },
    };
  }
}

export async function getDocuments(connected) {
  if (!connected) return [...localDocs];
  return fetchJson("/api/documents");
}

export async function getDocumentChunks(docId, connected) {
  if (!connected) {
    return (
      SEED_CHUNKS[docId] || [
        {
          id: makeId("chunk"),
          page: 1,
          chunk_index: 0,
          text: "Uploaded in offline browser mode. Connect the FastAPI backend to inspect extracted PDF chunks.",
        },
      ]
    );
  }
  return fetchJson(`/api/documents/${docId}/chunks`);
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

export async function renameConversation(convId, title, connected) {
  if (!connected) {
    const conv = localConvs.find((c) => c.id === convId);
    if (!conv) throw new Error("Conversation not found");
    conv.title = title;
    conv.updated_at = new Date().toISOString();
    return {
      id: conv.id,
      title: conv.title,
      created_at: conv.created_at,
      updated_at: conv.updated_at,
      message_count: conv.messages.length,
    };
  }
  return fetchJson(`/api/conversations/${convId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
}

export async function exportConversationMarkdown(convId, connected) {
  if (!connected) {
    const conv = localConvs.find((c) => c.id === convId);
    if (!conv) throw new Error("Conversation not found");
    const lines = [`# ${conv.title}`, "", `*Exported from StudyRAG*`, ""];
    for (const msg of conv.messages) {
      lines.push(`## ${msg.role === "user" ? "User" : "Assistant"}`, "", msg.content, "");
      if (msg.citations?.length) {
        lines.push("**Sources:**");
        for (const c of msg.citations) {
          lines.push(`- \`${c.filename}\` (p. ${c.page}): ${c.snippet}`);
        }
        lines.push("");
      }
    }
    return {
      filename: `${conv.title.replace(/[^a-zA-Z0-9_-]+/g, "-").toLowerCase() || "conversation"}.md`,
      content: lines.join("\n"),
    };
  }

  const res = await fetch(`/api/conversations/${convId}/export`);
  if (!res.ok) throw new Error(`Export failed (${res.status})`);
  const disp = res.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="([^"]+)"/);
  return {
    filename: match ? match[1] : "conversation.md",
    content: await res.text(),
  };
}

export async function deleteConversation(convId, connected) {
  if (!connected) {
    localConvs = localConvs.filter((c) => c.id !== convId);
    return;
  }
  await fetchJson(`/api/conversations/${convId}`, { method: "DELETE" });
}

export async function streamChatMessage(
  { conversationId, message, documentIds },
  connected,
  { onMeta, onToken, onDone }
) {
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
      pipeline_steps: [],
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

    const fullText =
      `Based on your active PDFs regarding **"${message}"**\n\n` +
      matched.map((c) => `- ${c.snippet} [${c.filename}, p. ${c.page}]`).join("\n");

    onMeta?.({
      conversation_id: conv.id,
      title: conv.title,
      user_message: userMessage,
      citations: matched,
      pipeline_steps: DEFAULT_STEPS,
    });

    const words = fullText.match(/\S+\s*|\n+/g) || [fullText];
    for (const word of words) {
      await new Promise((resolve) => setTimeout(resolve, 18));
      onToken?.(word);
    }

    const assistantMessage = {
      id: makeId("demo-msg"),
      role: "assistant",
      content: fullText,
      citations: matched,
      pipeline_steps: DEFAULT_STEPS,
      created_at: new Date().toISOString(),
    };

    conv.messages.push(userMessage, assistantMessage);
    conv.updated_at = new Date().toISOString();
    onDone?.({ assistant_message: assistantMessage });
    return;
  }

  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      conversation_id: conversationId || null,
      message,
      document_ids: documentIds?.length ? documentIds : null,
    }),
  });

  if (!res.ok || !res.body) {
    let detail = `Stream request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore non-JSON
    }
    throw new Error(detail);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const processBlock = (block) => {
    let event = "message";
    let dataStr = "";
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
    }
    if (!dataStr) return;
    const payload = JSON.parse(dataStr);
    if (event === "meta") onMeta?.(payload);
    else if (event === "token") onToken?.(payload.token);
    else if (event === "done") onDone?.(payload);
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";
    for (const block of blocks) {
      processBlock(block);
    }
  }

  if (buffer.trim()) {
    processBlock(buffer);
  }
}
