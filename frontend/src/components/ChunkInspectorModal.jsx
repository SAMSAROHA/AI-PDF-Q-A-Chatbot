import React, { useMemo, useState } from "react";
import { FileText, Search, X } from "lucide-react";

export default function ChunkInspectorModal({ doc, chunks, loading, onClose }) {
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return chunks;
    return chunks.filter(
      (c) =>
        c.text.toLowerCase().includes(q) ||
        String(c.page).includes(q) ||
        String(c.chunk_index).includes(q)
    );
  }, [chunks, query]);

  if (!doc) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title-group">
            <FileText size={18} />
            <div>
              <h3>{doc.filename}</h3>
              <p>
                {doc.page_count} page{doc.page_count === 1 ? "" : "s"} · {chunks.length} extracted
                chunk{chunks.length === 1 ? "" : "s"}
              </p>
            </div>
          </div>
          <button className="icon-btn modal-close" onClick={onClose} title="Close">
            <X size={18} />
          </button>
        </div>

        <div className="modal-search">
          <Search size={14} />
          <input
            type="text"
            placeholder="Filter chunks by keyword or page number..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="modal-body">
          {loading ? (
            <p className="modal-empty">Loading chunks...</p>
          ) : filtered.length === 0 ? (
            <p className="modal-empty">No matching chunks found.</p>
          ) : (
            filtered.map((chunk) => (
              <div key={chunk.id} className="chunk-card">
                <div className="chunk-meta">
                  <span>Chunk #{chunk.chunk_index}</span>
                  <span>Page {chunk.page}</span>
                </div>
                <p>{chunk.text}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
