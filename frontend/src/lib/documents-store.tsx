import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  askQuestion,
  BackendUnreachableError,
  deleteDocument,
  listDocuments,
  pingBackend,
  uploadDocument,
  type AskReply,
  type ChatMessage,
  type DocumentRecord,
} from "@/lib/api";
import { MOCK_DOCUMENTS, mockAnswer } from "@/lib/mock-data";

type Store = {
  documents: DocumentRecord[];
  loading: boolean;
  /** Why the documents could not be loaded, or null when they were. */
  loadError: string | null;
  retryLoad: () => void;
  /** Only ever changed by enterDemo/exitDemo, i.e. by the user. Never set it on failure. */
  demoMode: boolean;
  enterDemo: () => void;
  exitDemo: () => void;
  conversations: Record<string, ChatMessage[]>;
  upload: (file: File, onStage: (stage: string) => void) => Promise<DocumentRecord>;
  remove: (id: string) => Promise<void>;
  ask: (documentId: string, question: string) => Promise<void>;
  clearConversation: (documentId: string) => void;
};

const DocumentsContext = createContext<Store | null>(null);

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const uid = () => Math.random().toString(36).slice(2);

export function DocumentsProvider({ children }: { children: ReactNode }) {
  // Kept apart so sample data and the user's own documents can never end up in one list.
  const [realDocuments, setRealDocuments] = useState<DocumentRecord[]>([]);
  const [demoDocuments, setDemoDocuments] = useState<DocumentRecord[]>(MOCK_DOCUMENTS);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [demoMode, setDemoMode] = useState(false);
  const [conversations, setConversations] = useState<Record<string, ChatMessage[]>>({});
  const documents = demoMode ? demoDocuments : realDocuments;

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        if (!(await pingBackend())) throw new BackendUnreachableError();
        const docs = await listDocuments();
        if (!active) return;
        setRealDocuments(docs);
      } catch (error) {
        if (!active) return;
        setLoadError(error instanceof Error ? error.message : "Couldn't load your documents.");
      }
      setLoading(false);
    })();
    return () => {
      active = false;
    };
  }, [loadAttempt]);

  const retryLoad = useCallback(() => {
    setLoadError(null);
    setLoading(true);
    setLoadAttempt((attempt) => attempt + 1);
  }, []);

  const enterDemo = useCallback(() => setDemoMode(true), []);
  const exitDemo = useCallback(() => setDemoMode(false), []);

  const upload = useCallback<Store["upload"]>(
    async (file, onStage) => {
      if (demoMode) throw new Error("Uploads are off in demo mode. Exit the demo to upload.");
      onStage("Uploading...");
      const doc = await uploadDocument(file);
      onStage("Ready");
      setRealDocuments((prev) => [doc, ...prev]);
      return doc;
    },
    [demoMode],
  );

  const remove = useCallback<Store["remove"]>(
    async (id) => {
      if (!demoMode) {
        await deleteDocument(id);
      }
      const setDocuments = demoMode ? setDemoDocuments : setRealDocuments;
      setDocuments((prev) => prev.filter((doc) => doc.document_id !== id));
      setConversations((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
    },
    [demoMode],
  );

  const ask = useCallback<Store["ask"]>(
    async (documentId, question) => {
      const userMessage: ChatMessage = { id: uid(), role: "user", content: question };
      setConversations((prev) => ({
        ...prev,
        [documentId]: [...(prev[documentId] ?? []), userMessage],
      }));

      const numChunks = documents.find((d) => d.document_id === documentId)?.num_chunks ?? 5;
      let reply: AskReply;

      if (demoMode) {
        await wait(1200);
        reply = mockAnswer(question, numChunks);
      } else {
        reply = await askQuestion({ document_id: documentId, question });
      }

      const assistantMessage: ChatMessage = {
        id: uid(),
        role: "assistant",
        content: reply.answer,
        sources: reply.sources,
        cutOff: reply.answer_cut_off ?? false,
      };

      setConversations((prev) => ({
        ...prev,
        [documentId]: [...(prev[documentId] ?? []), assistantMessage],
      }));
    },
    [demoMode, documents],
  );

  const clearConversation = useCallback<Store["clearConversation"]>((documentId) => {
    setConversations((prev) => ({ ...prev, [documentId]: [] }));
  }, []);

  return (
    <DocumentsContext.Provider
      value={{
        documents,
        loading,
        loadError,
        retryLoad,
        demoMode,
        enterDemo,
        exitDemo,
        conversations,
        upload,
        remove,
        ask,
        clearConversation,
      }}
    >
      {children}
    </DocumentsContext.Provider>
  );
}

export function useDocuments() {
  const context = useContext(DocumentsContext);
  if (!context) throw new Error("useDocuments must be used inside DocumentsProvider");
  return context;
}
