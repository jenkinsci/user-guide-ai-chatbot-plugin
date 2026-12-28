import React, { useEffect, useState } from "react";
import { ChatPlaceholder } from "./ChatPlaceholder/ChatPlaceholder";
import ChatContent from "./ChatContent/ChatContent";
import ChatFooter from "./ChatFooter/ChatFooter";
import { apiCall } from "../../../api/api";
import {
  ChatEntity,
  QAPairEntity,
  QuestionEntity,
} from "../../../models/models";
import ErrorBanner from "../../ErrorBanner";
import { readStreamLines } from "./readStreamLines";

interface ChatViewProps {
  activeChatId: number | null;
  onCreateChat: (chat: ChatEntity) => void;
}

const QA_PAIR_LIMIT = 10;

function initialHistoryPage(chatId: number | null) {
  return { chatId, offset: 0, loading: chatId !== null, hasMoreOlder: chatId !== null };
}

export default function ChatView({
  activeChatId,
  onCreateChat,
}: ChatViewProps) {
  const [messages, setMessages] = useState<QAPairEntity[]>([]);
  const [isBotAnswering, setIsBotAnswering] = useState<boolean>(false);
  const [inputValue, setInputValue] = useState<string>("");
  const [historyPage, setHistoryPage] = useState(() =>
    initialHistoryPage(activeChatId),
  );

  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [contextUploads, setContextUploads] = useState(
    () => new Map<number | null, "uploading" | Date>(),
  );

  if (historyPage.chatId !== activeChatId) {
    setHistoryPage(initialHistoryPage(activeChatId));
    setMessages([]);
  }

  useEffect(() => {
    if (!historyPage.loading || historyPage.chatId === null) return;
    let ignore = false;

    const fetchMessages = async () => {
      try {
        const response = await apiCall({
          method: "GET",
          path: `chats/${historyPage.chatId}?limit=${QA_PAIR_LIMIT}&offset=${historyPage.offset}`,
        });

        if (!response.ok) {
          throw new Error(`HTTP Error: ${response.status}`);
        }

        const data = await response.json();
        if (ignore) return;

        const newMessages = data["items"]
          .map(
            (el: {
              id: number;
              chat_id: number;
              created_at: string;
              question: { id: number; content: string; created_at: string };
              answer?: { id: number; content: string; created_at: string };
            }) => new QAPairEntity(el),
          )
          .reverse();

        setMessages((old) => [...newMessages, ...old]);
        setHistoryPage({
          ...historyPage,
          offset: historyPage.offset + QA_PAIR_LIMIT,
          hasMoreOlder: newMessages.length === QA_PAIR_LIMIT,
          loading: false,
        });
      } catch (error) {
        if (ignore) return;
        console.error("Failed to fetch older messages:", error);
        setErrorMessage("Failed to load chat history. Please try again.");
        setHistoryPage({ ...historyPage, loading: false });
      }
    };

    void fetchMessages();
    return () => {
      ignore = true;
    };
  }, [historyPage]);

  const onLoadOlder = () => {
    setHistoryPage((page) =>
      page.hasMoreOlder && !page.loading ? { ...page, loading: true } : page,
    );
  };

  const createChat = async (title: string) => {
    setMessages([]); // Svuotiamo preventivamente lo stato

    const response = await apiCall({
      method: "POST",
      path: "chats",
      payload: {
        title: title.length > 80 ? title.slice(0, 80) + "..." : title,
      },
    });

    if (!response.ok) {
      throw new Error(`HTTP Error: ${response.status}`);
    }

    const data = await response.json();
    const newChat = new ChatEntity(data);

    setHistoryPage({
      chatId: newChat.id,
      offset: 0,
      loading: false,
      hasMoreOlder: false,
    });
    onCreateChat(newChat);
    return newChat.id;
  };

  const onSendMessage = async (
    prompt: string,
    customRollbackState?: QAPairEntity[],
  ) => {
    if (!prompt.trim()) return;

    setInputValue("");
    setIsBotAnswering(true);
    setErrorMessage(null);

    let snapshot: QAPairEntity[] = [];

    setMessages((prev) => {
      snapshot = customRollbackState || [...prev];
      return prev;
    });

    try {
      let newChatId;
      if (!activeChatId) newChatId = await createChat(prompt);

      const chatId = newChatId || activeChatId;
      const tempQaId = Date.now();

      const optimisticQaPair = new QAPairEntity({
        id: tempQaId,
        chat_id: chatId!,
        created_at: new Date().toISOString(),
        question: {
          id: tempQaId,
          content: prompt,
          created_at: new Date().toISOString(),
        },
        answer: {
          id: tempQaId + 1,
          content: "",
          created_at: new Date().toISOString(),
        },
      });

      setMessages((prev) => [...prev, optimisticQaPair]);

      const response = await apiCall({
        method: "POST",
        path: "messages/send",
        payload: {
          chat_id: chatId,
          content: prompt,
        },
      });

      if (!response.ok) {
        throw new Error(`HTTP Error: ${response.status}`);
      }

      if (!response.body) {
        throw new Error("ReadableStream is not supported.");
      }

      const streamReader = response.body.getReader();
      const textDecoder = new TextDecoder("utf-8");

      let isStreamComplete = false;
      let actualQaPairId: number | null = null;
      let buffer = "";

      while (!isStreamComplete) {
        const { value, done } = await streamReader.read();
        isStreamComplete = done;

        if (value) {
          buffer += textDecoder.decode(value, { stream: true });
          const { payloads, rest } = readStreamLines(buffer);
          buffer = rest;

          for (const line of payloads) {
            try {
              const data = JSON.parse(line);

              if (data["qa_pair_data"]) {
                actualQaPairId = data["qa_pair_data"];
              }

              const newContent: string = data["content"] || "";

              setMessages((prev) => {
                const updatedMessages = [...prev];

                // CRUCIAL FIX: Troviamo l'indice in base all'ID univoco, non all'ultima posizione
                const targetIndex = updatedMessages.findIndex(
                  (m) => m.id === tempQaId || m.id === actualQaPairId,
                );

                // Controllo di sicurezza che salva l'app dai crash se l'array è vuoto o il messaggio non esiste
                if (targetIndex === -1) return updatedMessages;

                const oldMessage = updatedMessages[targetIndex];

                const updatedAnswer = oldMessage?.answer
                  ? {
                      ...oldMessage.answer,
                      content: oldMessage.answer.content + newContent,
                    }
                  : undefined;

                updatedMessages[targetIndex] = Object.assign(
                  Object.create(Object.getPrototypeOf(oldMessage)),
                  oldMessage,
                  {
                    id:
                      actualQaPairId && oldMessage.id === tempQaId
                        ? actualQaPairId
                        : oldMessage.id,
                    answer: updatedAnswer,
                  },
                );

                return updatedMessages;
              });
            } catch (error) {
              console.warn("Failed to parse stream chunk:", line, error);
            }
          }
        }
      }
    } catch (error) {
      console.error("Error during message streaming:", error);

      setMessages(snapshot);

      setInputValue(prompt);

      setErrorMessage("Failed to send the message. Please try again.");
    } finally {
      setIsBotAnswering(false);
    }
  };

  const onEditMessage = async (question: QuestionEntity, newText: string) => {
    let snapshot: QAPairEntity[] = [];

    setMessages((prev) => {
      snapshot = [...prev];
      const targetIndex = prev.findIndex((m) => m.question.id === question.id);

      if (targetIndex === -1) return prev;
      return prev.slice(0, targetIndex);
    });

    await onSendMessage(newText, snapshot);
  };

  const onRetryMessage = async (question: QuestionEntity) => {
    let snapshot: QAPairEntity[] = [];

    setMessages((prev) => {
      snapshot = [...prev];
      const targetIndex = prev.findIndex((m) => m.question.id === question.id);

      if (targetIndex === -1) return prev;
      return prev.slice(0, targetIndex);
    });

    await onSendMessage(question.content, snapshot);
  };

  const onUploadContext = async () => {
    let chatId = activeChatId;
    setContextUploads((uploads) => new Map(uploads).set(activeChatId, "uploading"));
    try {
      if (chatId === null) {
        const rootElement = document.getElementById("jenkins-ai-chatbot-root");
        const currentPageName =
          rootElement?.getAttribute("data-current-screen") || "";
        const newId = await createChat("Debugging in " + currentPageName);
        chatId = newId;
        setContextUploads((uploads) => {
          const next = new Map(uploads);
          next.delete(null);
          return next.set(newId, "uploading");
        });
      }

      const targetId = chatId;
      await apiCall({
        method: "POST",
        path: `context/${targetId}`,
        payload: {},
      });
      const completedAt = new Date();
      setContextUploads((uploads) => new Map(uploads).set(targetId, completedAt));
    } catch (error) {
      setContextUploads((uploads) => {
        const next = new Map(uploads);
        next.delete(chatId);
        return next;
      });
      console.log(error);
      setErrorMessage("Failed to upload context. Please try again.");
    }
  };

  const handleCloseError = () => {
    setErrorMessage(null);
  };

  const isBotReasoning =
    isBotAnswering &&
    messages[messages.length - 1]?.answer?.content?.length === 0;

  return (
    <>
      {!activeChatId ? (
        <ChatPlaceholder
          onSuggestionClick={(prompt) => onSendMessage(prompt)}
        />
      ) : (
        <ChatContent
          key={activeChatId}
          messages={messages}
          isBotReasoning={isBotReasoning}
          onEditMessage={onEditMessage}
          onRetryMessage={onRetryMessage}
          isLoadingOlder={historyPage.loading}
          hasMoreOlder={historyPage.hasMoreOlder}
          onLoadOlder={onLoadOlder}
        />
      )}
      <ChatFooter
        activeChatId={activeChatId}
        uploadState={contextUploads.get(activeChatId)}
        onSendMessage={(prompt) => onSendMessage(prompt)}
        onUploadContext={onUploadContext}
        inputValue={inputValue}
        setInputValue={setInputValue}
      />

      <ErrorBanner message={errorMessage} handleCloseError={handleCloseError} />
    </>
  );
}
