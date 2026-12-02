
"use client";

// import { useState, useRef, useEffect, type FormEvent } from "react";
import { useState, useRef, useEffect, type FormEvent } from "react";
import { Suspense } from "react";

import { useAuth } from "../context/AuthContext";
//import { useRouter } from "next/navigation";
import { useRouter, useSearchParams } from "next/navigation";

type Attachment = {
  id: string;
  name: string;
  size: number;
  type: string;
};

// GoodPassword111

type Message = {
  id: number;
  role: "user" | "assistant";
  content: string;
  attachments?: Attachment[];
};

//export default function Home() {
export default function Home() {
  return (
    <Suspense fallback={<div>Loading chat...</div>}>
      <ChatContent />
    </Suspense>
  );
}

function ChatContent() {

  const { user, loading: authLoading, logout } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();

  const newChatRequested = searchParams.get("new") === "1";

  useEffect(() => {
    if (authLoading) return;

    if (!user) {
      router.replace("/login");
    } else if (user.must_change_password) {
    router.replace("/change-password");
    }
  }, [authLoading, user, router]);

  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const [historyLoading, setHistoryLoading] = useState(true);

  const [conversationId, setConversationId] = useState<string | null>(null);

  const [isArchived, setIsArchived] = useState(false);

  const [conversationMode, setConversationMode] = useState< "general" | "purchase" > ("general");






  /*useEffect(() => {
  if (authLoading || !user || user.must_change_password) return;

  //const savedId = sessionStorage.getItem("activeConversationId");
  const savedId = sessionStorage.getItem(`activeConversationId:${user.id}`);

  if (savedId) {
    setConversationId(savedId);
  } else {
    setHistoryLoading(false);
  }
  }, [authLoading, user]);*/

  useEffect(() => {
    if (authLoading || !user || user.must_change_password) return;

    if (newChatRequested) {

      chatGeneration.current += 1;
      skipNextRestore.current = false;
      setLoading(false);

      sessionStorage.removeItem(`activeConversationId:${user.id}`);

      setConversationId(null);
      setConversationMode("general");
      setIsArchived(false);
      setMessages([]);
      setInput("");
      setAttachments([]);
      setHistoryLoading(false);

      nextId.current = 0;

      router.replace("/");
      return;
    }

    const savedId = sessionStorage.getItem(
      `activeConversationId:${user.id}`
    );

    if (savedId) {
      setConversationId(savedId);
    } else {
      setHistoryLoading(false);
    }
  }, [authLoading, user, newChatRequested, router]);



  useEffect(() => {
    /*if (!conversationId || authLoading || !user || user.must_change_password) {
      return;
    }*/
    if (
      !conversationId ||
      authLoading ||
      !user ||
      user.must_change_password ||
      newChatRequested
    ) {
      return;
    }



    if (skipNextRestore.current) {
      skipNextRestore.current = false;
      return;
    }

    let cancelled = false;


    async function loadConversation() {
      setHistoryLoading(true);
      try {
        const response = await fetch(
          `http://localhost:8000/conversations/${conversationId}`,
          {
            credentials: "include",
          }
        );


        if (response.status === 404) {
          throw new Error("CONVERSATION_NOT_FOUND");
        }
        if (!response.ok) {
          throw new Error("Failed to load conversation");
        }

        const data = await response.json();

        if (cancelled || newChatRequested) return;

        setConversationMode(data.mode);
        setIsArchived(data.archived_at !== null);

        const restoredMessages: Message[] = data.messages.map(
          (
            message: {
              role: "user" | "assistant";
              content: string;
            },
            index: number
          ) => ({
            id: index,
            role: message.role,
            content: message.content,
          })
        );

        setMessages(restoredMessages);
        nextId.current = restoredMessages.length;

      } catch (error) {
          if (!cancelled && !newChatRequested) {
            if (
              error instanceof Error &&
              error.message === "CONVERSATION_NOT_FOUND"
            ) {
              sessionStorage.removeItem(`activeConversationId:${user!.id}`);
              setConversationId(null);
              setMessages([]);
              nextId.current = 0;
            } else {
              console.error("Failed to restore conversation:", error);
            }
          }
        } finally {
            if (!cancelled && !newChatRequested) {
              setHistoryLoading(false);
            }
          }
    }

    loadConversation();

    return () => {
      cancelled = true;
    };
  }, [conversationId, authLoading, user, newChatRequested]);



  const [attachments, setAttachments] = useState<File[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const nextId = useRef(0);
  const bottomRef = useRef<HTMLDivElement>(null);

  const skipNextRestore = useRef(false);

  const chatGeneration = useRef(0);

  useEffect(() => {
    if (messages.length === 0) return;
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  function handleFilesSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const selectedFiles = Array.from(e.target.files ?? []);
    setAttachments((prev) => [...prev, ...selectedFiles]);
    e.target.value = "";
  }

function removeAttachment(index: number) {
  setAttachments((prev) => prev.filter((_, i) => i !== index));
}

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    const requestGeneration = chatGeneration.current;

    const text = input.trim();

    //if (!text || loading) return;
    //if ((!text && attachments.length === 0) || loading) return;
    //if ((!text && attachments.length === 0) || loading || historyLoading) return;
    if (
      (!text && attachments.length === 0) ||
      loading ||
      historyLoading ||
      isArchived
    ) return;

    const selectedFiles = [...attachments];

    /*const userMessage: Message = {
      id: nextId.current++,
      role: "user",
      content: text,
    };*/

    const userMessage: Message = {
      id: nextId.current++,
      role: "user",
      content: text,
      // attachments: selectedFiles.map((file) => ({
      //attachments: attachments.map((file) => ({
      attachments: selectedFiles.map((file) => ({
        id: crypto.randomUUID(),
        name: file.name,
        size: file.size,
        type: file.type,
      })),
    };

    setMessages((prev) => [...prev, userMessage]);
    setInput("");
    setAttachments([]);
    setLoading(true);

    try {

      let activeConversationId = conversationId;

      // const response = await fetch("http://127.0.0.1:8000/chat", {
      //  method: "POST",
      //  headers: {
      //    "Content-Type": "application/json",
      //  },

      //body: JSON.stringify({messages: [...messages, userMessage].map(({ role, content }) => ({role, content,})),}),});
      //  body: JSON.stringify({
      //  messages: [...messages, userMessage].map((message) => ({
      //  role: message.role,
      //  content:
      //  message.content ||
      //  (message.attachments?.length
      //    ? `[Attached ${message.attachments.length} file(s) — not uploaded]`
      //    : ""),
      //      })),
      //    }),
      //  });

          // Create a conversation when sending the first message
          if (!conversationId && text) {
            const conversationResponse = await fetch(
              "http://localhost:8000/conversations",
              {
                method: "POST",
                credentials: "include",
                headers: {
                  "Content-Type": "application/json",
                },
                body: JSON.stringify({
                  mode: conversationMode,
                  message: text,
                }),
              }
            );

            if (!conversationResponse.ok) {
              throw new Error("Failed to create conversation");
            }

            const conversationData = await conversationResponse.json();

            if (requestGeneration !== chatGeneration.current) return;

            const newConversationId: string = conversationData.conversation_id;

            activeConversationId = newConversationId;

            skipNextRestore.current = true;

            setConversationId(newConversationId);

            /*sessionStorage.setItem(
              "activeConversationId",
              newConversationId
            );*/
            sessionStorage.setItem(`activeConversationId:${user!.id}`, newConversationId);


            //setConversationId(conversationData.conversation_id);
          }
          // Save subsequent user messages to the existing conversation
          else if (activeConversationId && text) {
            const messageResponse = await fetch(
              //`http://localhost:8000/conversations/${conversationId}/messages`,
              `http://localhost:8000/conversations/${activeConversationId}/messages`,
              {
                method: "POST",
                credentials: "include",
                headers: {
                  "Content-Type": "application/json",
                },
                body: JSON.stringify({
                  message: text,
                }),
              }
            );

            if (!messageResponse.ok) {
              throw new Error("Failed to save message");
            }
            if (requestGeneration !== chatGeneration.current) return;
          }


        // Create the multipart request body
        const formData = new FormData();

        if (!activeConversationId) {
          throw new Error("Conversation ID is missing");
        }

        formData.append("conversation_id", activeConversationId);




        // Prepare conversation history
        const conversation = [...messages, userMessage].map((message) => ({
          role: message.role,
          content:
            message.content ||
            (message.attachments?.length
              ? `[Attached ${message.attachments.length} file(s)]`
              : ""),
        }));

        // Add the conversation history as JSON text
        formData.append(
          "messages",
          //JSON.stringify({ messages: conversation })
          JSON.stringify(conversation)
        );

        // Add actual file bytes
        selectedFiles.forEach((file) => {
          formData.append("receipts", file);
        });

        // Send request to FastAPI
        //const response = await fetch("http://127.0.0.1:8000/chat", {
        const response = await fetch("http://localhost:8000/chat", {
          method: "POST",
          credentials: "include",
          body: formData,
        });


      // if (!response.ok) {
      //  throw new Error(`Server returned ${response.status}`);
      //}

      if (!response.ok) {
        const errorData = await response.json();

        throw new Error(
          typeof errorData.detail === "string"
            ? errorData.detail
            : `Server returned ${response.status}`
        );
      }

      const data = await response.json();

      if (requestGeneration !== chatGeneration.current) return;

      const assistantMessage: Message = {
        id: nextId.current++,
        role: "assistant",
        content: data.response,
      };

      setMessages((prev) => [...prev, assistantMessage]);
    } catch (error) {
      if (requestGeneration !== chatGeneration.current) return;
      console.error(error);

      setMessages((prev) => [
        ...prev,
        {
          id: nextId.current++,
          role: "assistant",
          // content: "Sorry, I couldn't connect to the server.",
          content:
            error instanceof Error
              ? error.message
              : "Something went wrong.",


        },
      ]);
    } finally {
      //setLoading(false);
      if (requestGeneration === chatGeneration.current) {
        setLoading(false);
      }
    }
  }

  function handleNewChat() {
    if (historyLoading || !user) return;
    chatGeneration.current += 1;
    skipNextRestore.current = false;
    setLoading(false);

    sessionStorage.removeItem(`activeConversationId:${user.id}`);

    setConversationId(null);
    setConversationMode("general");
    setIsArchived(false);
    setMessages([]);
    setInput("");
    setAttachments([]);

    nextId.current = 0;
  }

  async function handleLogout() {
    try {
      await logout();
      router.replace("/login");
    } catch (error) {
      console.error("Logout failed:", error);
      alert("Unable to log out. Please try again.");
    }
  }

  if (authLoading || !user || user.must_change_password) {
      return (
      <main className="flex h-screen items-center justify-center bg-zinc-950 text-white">
        <p>Checking authentication...</p>
      </main>
    );
  }
      return (
        <main className="flex h-screen flex-col bg-zinc-950 text-white">




          <header className="flex items-center justify-between border-b border-zinc-800 px-6 py-5">
            <div>
            <h1 className="text-xl font-semibold">Purchasing Assistant</h1>
            <p className="text-sm text-zinc-400">
              Company Purchasing Management
            </p>
            </div>
            <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={handleNewChat}
              disabled={historyLoading}
              className="rounded-full bg-zinc-800 px-4 py-2 text-sm font-medium text-zinc-200 hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              New Chat
            </button>
              <span className="text-sm text-zinc-400">
                {user.name}
              </span>

              <button
                type="button"
                onClick={handleLogout}
                className="rounded-lg border border-zinc-700 px-4 py-2 text-sm hover:bg-zinc-800"
              >
                Logout
              </button>
            </div>
          </header>

          <section className="mx-auto flex w-full max-w-3xl flex-1 flex-col overflow-hidden px-4">
            <div className="flex-1 space-y-5 overflow-y-auto py-8">
                {!historyLoading && messages.length === 0 && (
                  <div className="flex justify-center">
                    <div className="flex rounded-xl border border-zinc-700 bg-zinc-900 p-1">
                      <button
                        type="button"
                        onClick={() => setConversationMode("general")}
                        className={`rounded-lg px-5 py-2 text-sm font-medium transition-colors ${
                          conversationMode === "general"
                            ? "bg-zinc-700 text-white"
                            : "text-zinc-400 hover:text-white"
                        }`}
                      >
                        General Question
                      </button>

                      <button
                        type="button"
                        onClick={() => setConversationMode("purchase")}
                        className={`rounded-lg px-5 py-2 text-sm font-medium transition-colors ${
                          conversationMode === "purchase"
                            ? "bg-zinc-700 text-white"
                            : "text-zinc-400 hover:text-white"
                        }`}
                      >
                        Purchase Request
                      </button>

                    </div>
                  </div>
                )}
              {!historyLoading && messages.length === 0 && (
                <div className="flex h-full flex-col items-center justify-center text-center">
                  <h2 className="mb-3 text-3xl font-semibold">
                    {conversationMode === "general"
                      ? "How can I help you?"
                      : "What would you like to purchase?"}
                  </h2>
                  <p className="text-zinc-400">
                    {conversationMode === "general"
                      ? "Ask questions about company policies, procedures, or anything you need help with."
                      : "Tell me what you need to purchase, and I'll guide you through the process."}
                  </p>
                </div>
              )}

              {messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex ${
                    message.role === "user"
                      ? "justify-end"
                      : "justify-start"
                  }`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-3 ${
                      message.role === "user"
                        ? "bg-blue-600 text-white"
                        : "bg-zinc-800 text-zinc-100"
                    }`}
                  >
                    <div className="space-y-2">
                    {message.content && (
                      <p className="whitespace-pre-wrap">{message.content}</p>
                    )}

                    {message.attachments?.map((attachment) => (
                      <div
                        key={attachment.id}
                        className="rounded-lg border border-white/20 px-3 py-2 text-sm"
                      >
                        📎 {attachment.name}
                        <span className="ml-2 text-xs opacity-60">
                          {(attachment.size / 1024).toFixed(1)} KB
                        </span>
                      </div>
                    ))}
                  </div>
                  </div>
                </div>
              ))}

              {loading && (
                <div className="flex justify-start">
                  <div className="rounded-2xl bg-zinc-800 px-4 py-3 text-zinc-400">
                    Assistant is typing...
                  </div>
                </div>
              )}

              <div ref={bottomRef} />
            </div>
            {isArchived && !historyLoading && (
              <div className="border-t border-zinc-800 px-4 py-3 text-center text-sm text-zinc-400">
                This conversation is archived. Restore it from Chat History to continue.
              </div>
            )}
            <form onSubmit={handleSubmit} className="border-t border-zinc-800 py-5">

              {attachments.length > 0 && (
                <div className="mb-3 flex flex-wrap gap-2">
                  {attachments.map((file, index) => (
                    <div
                      key={`${file.name}-${index}`}
                      className="flex items-center gap-2 rounded-lg bg-zinc-800 px-3 py-2 text-sm"
                    >
                      <span>📎 {file.name}</span>

                      <button
                        type="button"
                        onClick={() => removeAttachment(index)}
                        className="text-zinc-400 hover:text-white"
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex items-end gap-3 rounded-xl border border-zinc-700 bg-zinc-900 p-3">
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".pdf,.png,.jpg,.jpeg,.webp"
                  disabled={isArchived || historyLoading}
                  onChange={handleFilesSelected}
                  className="hidden"
                />

                <button
                  type="button"
                  disabled={isArchived || historyLoading}
                  onClick={() => fileInputRef.current?.click()}
                  className="rounded-lg p-3 text-zinc-400 hover:bg-zinc-800 hover:text-white"
                  title="Attach files"
                >
                  📎
                </button>

                <textarea
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  disabled={isArchived || historyLoading}
                  placeholder={
                    isArchived
                      ? "This conversation is archived."
                      : "Ask about a purchase..."
                  }                  
                  rows={2}
                  //className="max-h-40 min-h-12 flex-1 resize-none bg-transparent p-2 text-white outline-none"
                  className="min-w-0 max-h-40 min-h-12 flex-1 resize-none bg-transparent p-2 text-white outline-none"
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      e.currentTarget.form?.requestSubmit();
                    }
                  }}
                />
                <button
                  type="submit"
                  disabled={
                    loading ||
                    historyLoading ||
                    isArchived ||
                    (!input.trim() && attachments.length === 0)
                  }
                  className="rounded-lg bg-white px-5 py-3 font-medium text-black hover:bg-zinc-200 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Send
                </button>
              </div>

              <p className="mt-3 text-center text-xs text-zinc-500">
                This is only the demo.
              </p>
            </form>
          </section>
        </main>
      );
    }
