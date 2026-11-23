
"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "../../context/AuthContext";

import { MessageCircle, ShoppingCart, Pencil, Check, X, Archive, ArchiveRestore} from "lucide-react";
import { createNodeInlinedDataStream } from "next/dist/server/app-render/stream-ops.web";


type Conversation = {
  id: string;
  title: string;
  mode: "general" | "purchase";
  created_at: string;
  updated_at: string;
  archived_at: string | null;
};

export default function ChatHistoryPage() {
  const router = useRouter();
  const { user } = useAuth();

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editedTitle, setEditedTitle] = useState("");

  const [saving, setSaving] = useState(false);

  const [activeTab, setActiveTab] = useState<"active" | "archived">("active");

  useEffect(() => {
    const savedTab = sessionStorage.getItem("chatHistoryTab");

    if (savedTab === "archived") {
      setActiveTab("archived");
    }
  }, []);

  function changeTab(tab: "active" | "archived") {
    sessionStorage.setItem("chatHistoryTab", tab);
    setActiveTab(tab);
  }


useEffect(() => {
  const controller = new AbortController();

  async function loadConversations() {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(
        `http://localhost:8000/conversations?archived=${activeTab === "archived"}`,
        {
          credentials: "include",
          signal: controller.signal,
        }
      );

      if (!response.ok) {
        throw new Error("Failed to load conversations");
      }

      const data: { conversations: Conversation[] } =
        await response.json();

      if (!controller.signal.aborted) {
        setConversations(data.conversations);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        console.error(error);
        setError("Unable to load conversations.");
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }

  loadConversations();

  return () => controller.abort();
}, [activeTab]);


  async function saveRename(conversationId: string) {
    const title = editedTitle.trim();

    if (!title || saving) return;

    setSaving(true);

    try {
      const response = await fetch(
        `http://localhost:8000/conversations/${conversationId}/rename`,
        {
          method: "PATCH",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ title }),
        }
      );

      if (!response.ok) {
        throw new Error("Failed to rename conversation");
      }

      setConversations((previous) =>
        previous.map((conversation) =>
          conversation.id === conversationId
            ? { ...conversation, title, updated_at: new Date().toISOString() }
            : conversation
        )
      );

      setEditingId(null);
      setEditedTitle("");
    } catch (error) {
      console.error(error);
      window.alert("Unable to rename conversation. Please try again.");
    } finally {
      setSaving(false);
    }
  }
async function archiveConversation(conversationId: string) {
  const confirmed = window.confirm(
    "Archive this conversation? You can restore it later."
  );

  if (!confirmed) return;

  try {
    const response = await fetch(
      `http://localhost:8000/conversations/${conversationId}/archive`,
      {
        method: "PATCH",
        credentials: "include",
      }
    );

    if (!response.ok) {
      throw new Error("Failed to archive conversation");
    }

    setConversations((previous) =>
      previous.filter(
        (conversation) => conversation.id !== conversationId
      )
    );

  } catch (error) {
    console.error(error);
    window.alert("Unable to archive conversation. Please try again.");
  }
}

async function restoreConversation(conversationId: string) {
  try {
    const response = await fetch(
      `http://localhost:8000/conversations/${conversationId}/restore`,
      {
        method: "PATCH",
        credentials: "include",
      }
    );

    if (!response.ok) {
      throw new Error("Failed to restore conversation");
    }

    setConversations((previous) =>
      previous.filter(
        (conversation) => conversation.id !== conversationId
      )
    );

  } catch (error) {
    console.error(error);
    window.alert("Unable to restore conversation. Please try again.");
  }
}

  return (
    <main className="p-8 text-white">
      <h1 className="text-2xl font-semibold">
        Chat History
      </h1>

      <p className="mt-2 text-zinc-400">
        View and manage your previous conversations.
      </p>
      <div className="mt-6 flex gap-2 border-b border-zinc-800 pb-3">
        <button
          type="button"
          //onClick={() => setActiveTab("active")}
          onClick={() => changeTab("active")}
          className={`rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
            activeTab === "active"
              ? "bg-blue-600 text-white"
              : "text-zinc-400 hover:bg-zinc-800 hover:text-white"
          }`}
        >
          Active
        </button>

        <button
          type="button"
          //onClick={() => setActiveTab("archived")}
          onClick={() => changeTab("archived")}
          className={`rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
            activeTab === "archived"
              ? "bg-blue-600 text-white"
              : "text-zinc-400 hover:bg-zinc-800 hover:text-white"
          }`}
        >
          Archived
        </button>
      </div>
      <div className="mt-8 space-y-3">
        {loading ? (
          <p className="text-zinc-400">Loading conversations...</p>
        ) : error ? (
          <p className="text-red-400">{error}</p>
        ) : conversations.length === 0 ? (
          <p className="text-zinc-400">No conversations yet.</p>
        ) : (
          conversations.map((conversation) => (
            <div
              key={conversation.id}
              className="flex items-center gap-3 rounded-xl border border-zinc-800 bg-zinc-900 p-4 hover:bg-zinc-800"
            >
              {editingId === conversation.id ? (
                <div className="min-w-0 flex-1">
                  <input
                    type="text"
                    value={editedTitle}
                    onChange={(e) => setEditedTitle(e.target.value)}
                    maxLength={100}
                    autoFocus
                    aria-label="New conversation title"
                    className="w-full rounded-lg border border-zinc-600 bg-zinc-800 px-3 py-2 text-white outline-none focus:border-blue-400"
                  />
                </div>
              ) : (
              <button
                type="button"
                disabled={!user}
                onClick={() => {
                if (!user) return;

                sessionStorage.setItem(
                  `activeConversationId:${user.id}`,
                  conversation.id
                );

                router.push("/");
              }}
              className="min-w-0 flex-1 cursor-pointer text-left disabled:opacity-50"
            >
              <div className="flex items-center gap-3">
                {conversation.mode === "purchase" ? (
                  <ShoppingCart size={20} className="text-blue-400" />
                ) : (
                  <MessageCircle size={20} className="text-zinc-400" />
                )}

              <h2 className="font-medium">{conversation.title}</h2>

              </div>
              <p className="mt-1 text-sm text-zinc-400">
                {conversation.mode === "purchase"
                  ? "Purchase Request"
                  : "General Question"}
              </p>
              <p className="mt-2 text-xs text-zinc-500">
                Last updated: {new Date(conversation.updated_at).toLocaleString()}
              </p>
            </button>
            )}
            {editingId === conversation.id ? (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => saveRename(conversation.id)}
                  disabled={saving || !editedTitle.trim()}
                  aria-label="Save conversation title"
                  title="Save"
                  className="rounded-lg p-2 text-green-400 hover:bg-zinc-700 disabled:opacity-40"
                >
                  <Check size={18} />
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setEditingId(null);
                    setEditedTitle("");
                  }}
                  disabled={saving}
                  aria-label="Cancel renaming"
                  title="Cancel"
                  className="rounded-lg p-2 text-red-400 hover:bg-zinc-700 disabled:opacity-40"
                >
                  <X size={18} />
                </button>
              </div>
            ) : activeTab === "active" ? (
              <button
                type="button"
                onClick={() => {
                  setEditingId(conversation.id);
                  setEditedTitle(conversation.title);
                }}
                disabled={!user || saving}
                aria-label={`Rename ${conversation.title}`}
                title="Rename conversation"
                className="rounded-lg p-2 text-zinc-400 transition-colors hover:bg-zinc-700 hover:text-white"
              >
                <Pencil size={18} />
              </button>
            ) : null}
              <button
                type="button"
                onClick={() =>
                  activeTab === "archived"
                    ? restoreConversation(conversation.id)
                    : archiveConversation(conversation.id)
                }
                disabled={!user || saving || editingId !== null}
                aria-label={`${
                  activeTab === "archived" ? "Restore" : "Archive"
                } ${conversation.title}`}
                title={
                  activeTab === "archived"
                    ? "Restore conversation"
                    : "Archive conversation"
                }
                className="rounded-lg p-2 text-zinc-400 transition-colors hover:bg-zinc-700 hover:text-white disabled:opacity-40"
              >
                {activeTab === "archived" ? (
                  <ArchiveRestore size={18} />
                ) : (
                  <Archive size={18} />
                )}
              </button>
            </div>
          ))
        )}
      </div>
    </main>
  );
}
