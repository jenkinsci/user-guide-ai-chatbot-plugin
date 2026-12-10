import React, { useCallback, useEffect, useState, useRef } from "react";
import { ChatPlaceholder } from "./ChatPlaceholder/ChatPlaceholder";
import ChatContent from "./ChatContent/ChatContent";
import ChatFooter from "./ChatFooter/ChatFooter";
import { ApiError, apiCall } from "../../../api/api";
import {
  ChatEntity,
  QAPairEntity,
  QuestionEntity,
} from "../../../models/models";
import ErrorBanner from "../../ErrorBanner";

interface ChatViewProps {
  activeChatId: number | null;
  onCreateChat: (chat: ChatEntity) => void;
}

const QA_PAIR_LIMIT = 10;
const ANSWER_POLL_MS = 2000;
// Stop takes the send button's place, so a double click on send must not hit it
const STOP_ARM_MS = 600;

export default function ChatView({
  activeChatId,
  onCreateChat,
}: ChatViewProps) {
  const [messages, setMessages] = useState<QAPairEntity[]>([]);
  const [isBotAnswering, setIsBotAnswering] = useState<boolean>(false);
  // An answer the server is still generating that this view is not streaming,
  // e.g. after a reload in the middle of an answer
  const [isRemoteAnswering, setIsRemoteAnswering] = useState<boolean>(false);
  const isAnswering = isBotAnswering || isRemoteAnswering;
  const [inputValue, setInputValue] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [hasMoreOlder, setHasMoreOlder] = useState<boolean>(true);

  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // An edit that failed before the server took it, reopened with its text
  const [failedEdit, setFailedEdit] = useState<{
    questionId: number;
    text: string;
  } | null>(null);

  const skipResetRef = useRef(false);
  const streamChatIdRef = useRef<number | null>(null);
  // The turn being streamed, known once the server has started its answer
  const streamQaPairIdRef = useRef<number | null>(null);
  const stopRequestedRef = useRef(false);
  const [isStopArmed, setIsStopArmed] = useState<boolean>(true);
  const stopArmTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // The chat on screen, for async work that started while another chat was open
  const activeChatIdRef = useRef<number | null>(activeChatId);
  // The sent pair shown before the server has given it an id
  const unconfirmedQaIdRef = useRef<number | null>(null);
  // Bumped by every reload, so history requests started before it are ignored
  const fetchGenerationRef = useRef(0);
  // The reload in flight, which a send waits for so it cannot replace the new turn
  const pendingReloadRef = useRef<Promise<void> | null>(null);
  // Cancels a send that is still waiting for that reload, used by Stop
  const cancelWaitingSendRef = useRef<(() => void) | null>(null);
  // What the latest history load said, read by a send right after it waited
  const isRemoteAnsweringRef = useRef(false);
  const isPollingRef = useRef(false);

  useEffect(() => {
    activeChatIdRef.current = activeChatId;
  }, [activeChatId]);

  // The view is remounted when the user opens another chat. Its answer keeps
  // running on the server and shows up again when that chat is opened.
  const isMountedRef = useRef(false);
  const streamReaderRef =
    useRef<ReadableStreamDefaultReader<Uint8Array> | null>(null);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      streamReaderRef.current?.cancel().catch(() => {});
    };
  }, []);

  // A reload replaces the list in one step instead of emptying it first, so the
  // loaded turns (and any question being edited) stay on screen meanwhile
  const fetchMessages = useCallback(
    async (chatId: number, pairOffset: number, replace = false) => {
      const generation = fetchGenerationRef.current;
      const isCurrent = () =>
        generation === fetchGenerationRef.current &&
        activeChatIdRef.current === chatId;
      setLoading(true);

      try {
        const response = await apiCall({
          method: "GET",
          path: `chats/${chatId}?limit=${QA_PAIR_LIMIT}&offset=${pairOffset}`,
        });

        if (!response.ok) {
          throw new Error(`HTTP Error: ${response.status}`);
        }

        const data = await response.json();

        if (!isCurrent()) return;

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

        if (pairOffset === 0) {
          isRemoteAnsweringRef.current = Boolean(data["is_answering"]);
          setIsRemoteAnswering(isRemoteAnsweringRef.current);
        }

        if (replace) {
          setHasMoreOlder(newMessages.length === QA_PAIR_LIMIT);
          setMessages(newMessages);
          return;
        }

        if (newMessages.length < QA_PAIR_LIMIT) {
          setHasMoreOlder(false);
        }

        setMessages((old) => {
          const loadedIds = new Set(old.map((m) => m.id));
          return [
            ...newMessages.filter((m: QAPairEntity) => !loadedIds.has(m.id)),
            ...old,
          ];
        });
      } catch (error) {
        if (!isCurrent()) return;
        console.error("Failed to fetch older messages:", error);
        setErrorMessage("Failed to load chat history. Please try again.");
      } finally {
        // A newer reload is still loading
        if (generation === fetchGenerationRef.current) setLoading(false);
      }
    },
    [],
  );

  // Every loaded pair with a server id exists on the server, newest first, so
  // their count is the offset. It stays right after edit and retry replace turns.
  const onLoadOlder = () => {
    if (!activeChatId || loading) return;
    const confirmedPairs = messages.filter(
      (m) => m.id !== unconfirmedQaIdRef.current,
    ).length;
    fetchMessages(activeChatId, confirmedPairs);
  };

  const reloadMessages = useCallback(
    async (chatId: number) => {
      if (activeChatIdRef.current !== chatId) return;
      fetchGenerationRef.current += 1;
      const reload = fetchMessages(chatId, 0, true);
      pendingReloadRef.current = reload;
      try {
        await reload;
      } finally {
        if (pendingReloadRef.current === reload)
          pendingReloadRef.current = null;
      }
    },
    [fetchMessages],
  );

  // Show the answer once the server finishes it
  useEffect(() => {
    if (!isRemoteAnswering || !activeChatId) return;

    const interval = setInterval(async () => {
      // A slow check must not overlap the next one
      if (isPollingRef.current) return;
      isPollingRef.current = true;
      try {
        const response = await apiCall({
          method: "GET",
          path: `chats/${activeChatId}?limit=1&offset=0`,
        });
        if (!(await response.json())["is_answering"]) {
          await reloadMessages(activeChatId);
        }
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          // The chat was deleted, which also stopped its answer
          isRemoteAnsweringRef.current = false;
          setIsRemoteAnswering(false);
          return;
        }
        console.error("Failed to check the answer status:", error);
      } finally {
        isPollingRef.current = false;
      }
    }, ANSWER_POLL_MS);

    return () => clearInterval(interval);
  }, [isRemoteAnswering, activeChatId, reloadMessages]);

  useEffect(() => {
    if (!activeChatId) {
      setMessages([]);
      setHasMoreOlder(true);
      isRemoteAnsweringRef.current = false;
      setIsRemoteAnswering(false);
      return;
    }

    if (skipResetRef.current) {
      skipResetRef.current = false;
      return;
    }

    isRemoteAnsweringRef.current = false;
    setIsRemoteAnswering(false);
    reloadMessages(activeChatId);

    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeChatId]);

  const createChat = async (title: string) => {
    skipResetRef.current = true; // Alziamo la bandierina protettiva
    setHasMoreOlder(false);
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

    onCreateChat(newChat);
    return newChat.id;
  };

  // Stops only the answer of qaPairId, so a stop that arrives after another tab
  // replaced that answer does not stop the new one
  const requestStop = async (chatId: number, qaPairId: number) => {
    const response = await apiCall({
      method: "POST",
      path: `chats/${chatId}/stop?qa_pair_id=${qaPairId}`,
    });
    if (!response.ok) {
      throw new Error(`HTTP Error: ${response.status}`);
    }
  };

  const onSendMessage = async (
    prompt: string,
    rollbackSnapshot?: { messages: QAPairEntity[] },
    request?: { method: "POST" | "PUT"; path: string; payload?: object },
    editedQuestionId?: number,
  ) => {
    if (!prompt.trim() || isAnswering) return;

    setInputValue("");
    // Edit and retry remove turns, so a reopened edit box would be out of date
    if (request) setFailedEdit(null);
    setIsBotAnswering(true);
    setErrorMessage(null);
    stopRequestedRef.current = false;
    setIsStopArmed(false);
    if (stopArmTimerRef.current) clearTimeout(stopArmTimerRef.current);
    stopArmTimerRef.current = setTimeout(
      () => setIsStopArmed(true),
      STOP_ARM_MS,
    );

    // Once the server accepts the request it has changed the chat (new turn, or
    // turns removed by edit and retry), so a failure after that must not restore
    // the old view
    let accepted = false;
    let chatId: number | null = null;

    // React may run state updaters later than the call, so the snapshot is filled
    // by one and restored by another, which runs after it
    const snapshot = rollbackSnapshot ?? { messages: [] };

    try {
      // A history reload replaces the whole list, so it has to land before the new
      // turn is added, e.g. a send right after the chat was opened. Stop cancels
      // the send while it waits, which is also the way out if the reload hangs.
      let waited = false;
      while (pendingReloadRef.current) {
        const pendingReload = pendingReloadRef.current;
        const reloadLanded = await new Promise<boolean>((resolve) => {
          cancelWaitingSendRef.current = () => resolve(false);
          pendingReload.then(
            () => resolve(true),
            () => resolve(true),
          );
        });
        cancelWaitingSendRef.current = null;

        if (!reloadLanded) {
          setInputValue(prompt);
          return;
        }
        waited = true;
      }
      if (waited) {
        if (isRemoteAnsweringRef.current) {
          // Same as a 409: nothing is sent, the running answer is shown instead
          setInputValue(prompt);
          setErrorMessage("An answer is still being generated in this chat.");
          return;
        }
      }

      if (!rollbackSnapshot) {
        setMessages((prev) => {
          snapshot.messages = [...prev];
          return prev;
        });
      }

      let newChatId;
      if (!activeChatId) newChatId = await createChat(prompt);

      chatId = newChatId || activeChatId;
      streamChatIdRef.current = chatId;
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

      unconfirmedQaIdRef.current = tempQaId;
      setMessages((prev) => [...prev, optimisticQaPair]);

      const response = await apiCall(
        request ?? {
          method: "POST",
          path: "messages/send",
          payload: {
            chat_id: chatId,
            content: prompt,
          },
        },
      );

      if (!response.ok) {
        throw new Error(`HTTP Error: ${response.status}`);
      }
      accepted = true;

      if (!response.body) {
        throw new Error("ReadableStream is not supported.");
      }

      const streamReader = response.body.getReader();
      const textDecoder = new TextDecoder("utf-8");

      streamReaderRef.current = streamReader;
      if (!isMountedRef.current) {
        await streamReader.cancel();
        return;
      }

      let isStreamComplete = false;
      let hasEnded = false;
      let generationError: string | null = null;
      let actualQaPairId: number | null = null;
      let buffer = "";

      while (!isStreamComplete) {
        const { value, done } = await streamReader.read();
        isStreamComplete = done;

        if (value) {
          buffer += textDecoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          for (let line of lines) {
            line = line.trim();
            if (!line) continue;

            if (line.startsWith("data: ")) {
              line = line.replace(/^data:\s*/, "");
            }

            if (line === "[DONE]") continue;

            try {
              const data = JSON.parse(line);

              if (data["qa_pair_id"]) {
                actualQaPairId = data["qa_pair_id"];
                streamQaPairIdRef.current = actualQaPairId;
                unconfirmedQaIdRef.current = null;
              }

              if (["done", "stopped", "error"].includes(data["event"])) {
                hasEnded = true;
              }

              if (data["event"] === "error") {
                generationError = data["detail"] || "Generation failed";
              }

              // Stop was pressed before the server had started the answer
              if (
                data["event"] === "started" &&
                stopRequestedRef.current &&
                actualQaPairId !== null
              ) {
                requestStop(chatId!, actualQaPairId).catch((error) =>
                  console.error("Failed to stop the answer:", error),
                );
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

      if (!hasEnded) {
        throw new Error("The answer stream closed before the answer ended.");
      }

      // The streamed text may not match what was saved, so show the server's copy
      if (generationError && isMountedRef.current) {
        setErrorMessage(`${generationError}. Reloading the chat.`);
        await reloadMessages(chatId!);
      }
    } catch (error) {
      // The user opened another chat, so the answer is left to the server
      if (!isMountedRef.current) return;

      console.error("Error during message streaming:", error);

      if (error instanceof ApiError && error.status === 409 && chatId) {
        // The chat already has an answer running that this view did not start.
        // Nothing was sent; show that answer so it can be stopped
        setInputValue(prompt);
        setErrorMessage("An answer is still being generated in this chat.");
        await reloadMessages(chatId);
      } else if (accepted && chatId) {
        // The answer keeps running on the server; show the chat as it is there
        setErrorMessage(
          "Lost the connection to the answer. Reloading the chat.",
        );
        await reloadMessages(chatId);
      } else if (
        error instanceof ApiError &&
        error.status === 404 &&
        request &&
        chatId
      ) {
        // Another tab already replaced or removed this turn, so the snapshot is stale
        setErrorMessage(
          "This message was changed or removed elsewhere. Reloading the chat.",
        );
        await reloadMessages(chatId);
      } else if (request && chatId) {
        // The request may still have reached the server, so the restored turns are
        // checked against it. An edit's text goes back into its own edit box.
        setMessages(() => snapshot.messages);
        if (editedQuestionId !== undefined) {
          setFailedEdit({ questionId: editedQuestionId, text: prompt });
        }
        setErrorMessage("Failed to send the message. Please try again.");
        await reloadMessages(chatId);
      } else {
        setMessages(() => snapshot.messages);
        setInputValue(prompt);
        setErrorMessage("Failed to send the message. Please try again.");
      }
    } finally {
      unconfirmedQaIdRef.current = null;
      streamChatIdRef.current = null;
      streamQaPairIdRef.current = null;
      streamReaderRef.current = null;
      setIsBotAnswering(false);
    }
  };

  // The stream ends by itself once the server has saved the stopped answer
  const onStopAnswer = async () => {
    // Nothing was sent yet, so cancelling the send is enough
    if (cancelWaitingSendRef.current) {
      cancelWaitingSendRef.current();
      return;
    }

    // If the server has not started the answer yet, the stream stops it on "started"
    stopRequestedRef.current = true;

    const chatId = streamChatIdRef.current ?? activeChatId;
    if (!chatId) return;

    // The answer this view streams, or else the running one, which is the newest turn
    const qaPairId = streamChatIdRef.current
      ? streamQaPairIdRef.current
      : (messages[messages.length - 1]?.id ?? null);
    if (qaPairId === null) return;

    try {
      await requestStop(chatId, qaPairId);
      if (isRemoteAnswering) await reloadMessages(chatId);
    } catch (error) {
      console.error("Failed to stop the answer:", error);
      setErrorMessage("Failed to stop the answer. Please try again.");
    }
  };

  const onEditMessage = async (question: QuestionEntity, newText: string) => {
    // During a reload the turns about to be removed may not be the server's
    if (isAnswering || pendingReloadRef.current) return;
    const qaPairId = messages.find((m) => m.question.id === question.id)?.id;
    if (qaPairId === undefined) return;

    const snapshot = { messages: [] as QAPairEntity[] };

    setMessages((prev) => {
      snapshot.messages = [...prev];
      const targetIndex = prev.findIndex((m) => m.question.id === question.id);

      if (targetIndex === -1) return prev;
      return prev.slice(0, targetIndex);
    });

    await onSendMessage(
      newText,
      snapshot,
      {
        method: "PUT",
        path: `messages/${qaPairId}/edit`,
        payload: { new_content: newText },
      },
      question.id,
    );
  };

  const onRetryMessage = async (question: QuestionEntity) => {
    if (isAnswering || pendingReloadRef.current) return;
    const qaPairId = messages.find((m) => m.question.id === question.id)?.id;
    if (qaPairId === undefined) return;

    const snapshot = { messages: [] as QAPairEntity[] };

    setMessages((prev) => {
      snapshot.messages = [...prev];
      const targetIndex = prev.findIndex((m) => m.question.id === question.id);

      if (targetIndex === -1) return prev;
      return prev.slice(0, targetIndex);
    });

    await onSendMessage(question.content, snapshot, {
      method: "POST",
      path: `messages/${qaPairId}/retry`,
    });
  };

  const onUploadContext = async () => {
    try {
      let newChatId;
      if (!activeChatId) {
        const rootElement = document.getElementById("jenkins-ai-chatbot-root");
        const currentPageName =
          rootElement?.getAttribute("data-current-screen") || "";
        newChatId = await createChat("Debugging in " + currentPageName);
      }

      const chatId = newChatId || activeChatId;

      const response = await apiCall({
        method: "POST",
        path: `context/${chatId}`,
        payload: {},
      });
    } catch (error) {
      console.log(error);
      setErrorMessage("Failed to upload context. Please try again.");
      return false;
    }

    return true;
  };

  const handleCloseError = () => {
    setErrorMessage(null);
  };

  const isBotReasoning =
    isRemoteAnswering ||
    (isBotAnswering &&
      messages[messages.length - 1]?.answer?.content?.length === 0);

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
          isAnswering={isAnswering}
          onEditMessage={onEditMessage}
          onRetryMessage={onRetryMessage}
          failedEdit={failedEdit}
          isLoadingOlder={loading}
          hasMoreOlder={hasMoreOlder}
          onLoadOlder={onLoadOlder}
        />
      )}
      <ChatFooter
        activeChatId={activeChatId}
        onSendMessage={(prompt) => onSendMessage(prompt)}
        isAnswering={isAnswering}
        canStop={isStopArmed}
        onStopAnswer={onStopAnswer}
        onUploadContext={onUploadContext}
        inputValue={inputValue}
        setInputValue={setInputValue}
      />

      <ErrorBanner message={errorMessage} handleCloseError={handleCloseError} />
    </>
  );
}
