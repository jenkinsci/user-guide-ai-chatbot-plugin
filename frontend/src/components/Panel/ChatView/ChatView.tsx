import React, { useCallback, useEffect, useState, useRef } from "react";
import { Box } from "@mui/material";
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
import RejectedEdit from "./RejectedEdit";
import { readStreamLines } from "./readStreamLines";

// The view before an edit, retry or send. qaPairId is the edited or retried turn.
interface Snapshot {
  messages: QAPairEntity[];
  qaPairId?: number;
}

interface ChatViewProps {
  activeChatId: number | null;
  onCreateChat: (chat: ChatEntity) => void;
  inputValue: string;
  setInputValue: React.Dispatch<React.SetStateAction<string>>;
  // For a request that fails after the user opened another chat
  onErrorAfterLeaving: (message: string) => void;
}

const QA_PAIR_LIMIT = 10;
const MAX_QA_PAIR_LIMIT = 100;
const ANSWER_POLL_MS = 2000;
// Stop takes the send button's place, so a double click on send must not hit it
const STOP_ARM_MS = 600;
const STOP_FAILED_AFTER_LEAVING = "Failed to stop the answer in another chat.";

export default function ChatView({
  activeChatId,
  onCreateChat,
  inputValue,
  setInputValue,
  onErrorAfterLeaving,
}: ChatViewProps) {
  const [messages, setMessages] = useState<QAPairEntity[]>([]);
  const [isBotAnswering, setIsBotAnswering] = useState<boolean>(false);
  // An answer the server is still generating that this view is not streaming,
  // e.g. after a reload in the middle of an answer
  const [isRemoteAnswering, setIsRemoteAnswering] = useState<boolean>(false);
  const isAnswering = isBotAnswering || isRemoteAnswering;
  const [loading, setLoading] = useState<boolean>(false);
  const [hasMoreOlder, setHasMoreOlder] = useState<boolean>(true);

  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Text of the open edit boxes by turn id. Kept here because a box is removed with
  // its turn, which can come back or be gone for good
  const [edits, setEdits] = useState<Record<number, string>>({});
  // Edits of turns that no longer exist, so they have no edit box to go back to
  const [rejectedEdits, setRejectedEdits] = useState<
    { id: number; text: string }[]
  >([]);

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
  const pendingReloadRef = useRef<Promise<unknown> | null>(null);
  const [isReloading, setIsReloading] = useState<boolean>(false);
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
      // A stop pressed before "started" is sent from the stream, so keep reading
      if (stopRequestedRef.current && streamQaPairIdRef.current === null)
        return;
      streamReaderRef.current?.cancel().catch(() => {});
    };
  }, []);

  const requestHistory = async (
    chatId: number,
    beforeId: number | null,
    limit: number,
  ) => {
    const response = await apiCall({
      method: "GET",
      path:
        `chats/${chatId}?limit=${limit}` +
        (beforeId === null ? "&offset=0" : `&before_id=${beforeId}`),
    });

    if (!response.ok) {
      throw new Error(`HTTP Error: ${response.status}`);
    }

    const data = await response.json();
    const turns: QAPairEntity[] = data["items"]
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
    return { turns, isAnswering: Boolean(data["is_answering"]) };
  };

  // Each page replaces only the loaded turns it covers. keepOlder leaves the older
  // ones on screen until their page lands.
  const fetchMessages = useCallback(
    async (
      chatId: number,
      beforeId: number | null,
      limit = QA_PAIR_LIMIT,
      keepOlder = false,
    ): Promise<QAPairEntity[] | null> => {
      const generation = fetchGenerationRef.current;
      const isCurrent = () =>
        generation === fetchGenerationRef.current &&
        activeChatIdRef.current === chatId;
      setLoading(true);

      try {
        const { turns: newMessages, isAnswering: isAnsweringNow } =
          await requestHistory(chatId, beforeId, limit);

        if (!isCurrent()) return null;

        if (beforeId === null) {
          isRemoteAnsweringRef.current = isAnsweringNow;
          setIsRemoteAnswering(isRemoteAnsweringRef.current);
        }

        const isLastPage = newMessages.length < limit;
        setHasMoreOlder(!isLastPage);
        setMessages((old) => [
          ...(keepOlder && !isLastPage
            ? old.filter((m) => m.id > 0 && m.id < newMessages[0].id)
            : []),
          ...newMessages,
          // A turn without a server id yet is the newest one
          ...(beforeId === null
            ? []
            : old.filter((m) => m.id < 0 || m.id >= beforeId)),
        ]);
        return newMessages;
      } catch (error) {
        if (isCurrent()) {
          console.error("Failed to fetch older messages:", error);
          setErrorMessage("Failed to load chat history. Please try again.");
        }
        return null;
      } finally {
        // A newer reload is still loading
        if (generation === fetchGenerationRef.current) setLoading(false);
      }
    },
    [],
  );

  // A poll or Stop may have started before the user loaded older turns.
  const loadedPairCountRef = useRef(0);
  useEffect(() => {
    loadedPairCountRef.current = messages.length;
  }, [messages.length]);

  // pairsToKeep keeps already loaded turns on screen. Returns the newest page, or
  // null if that one failed to load.
  const reloadMessages = useCallback(
    async (chatId: number, pairsToKeep = loadedPairCountRef.current) => {
      if (activeChatIdRef.current !== chatId) return null;
      fetchGenerationRef.current += 1;
      const reload = (async () => {
        let limit = Math.min(
          MAX_QA_PAIR_LIMIT,
          Math.max(QA_PAIR_LIMIT, pairsToKeep),
        );
        const newestPage = await fetchMessages(
          chatId,
          null,
          limit,
          limit < pairsToKeep,
        );
        let page = newestPage;
        let loaded = page?.length ?? 0;
        // Older pages, e.g. for a failed edit far back. A short page is the last one.
        while (page?.length === limit && loaded < pairsToKeep) {
          limit = Math.min(MAX_QA_PAIR_LIMIT, pairsToKeep - loaded);
          page = await fetchMessages(
            chatId,
            page[0].id,
            limit,
            loaded + limit < pairsToKeep,
          );
          loaded += page?.length ?? 0;
        }
        return newestPage;
      })();
      pendingReloadRef.current = reload;
      setIsReloading(true);
      try {
        return await reload;
      } finally {
        if (pendingReloadRef.current === reload) {
          pendingReloadRef.current = null;
          setIsReloading(false);
        }
      }
    },
    [fetchMessages],
  );

  // Pages from the oldest loaded turn rather than by count, which would skip turns
  // after another tab edited the chat
  const onLoadOlder = () => {
    // Wait until the server confirms the new turn
    if (!activeChatId || loading || unconfirmedQaIdRef.current !== null) return;
    const oldestId = messages[0]?.id ?? null;
    if (oldestId === null || oldestId < 0) {
      // No turn with a server id to page from
      reloadMessages(activeChatId);
      return;
    }
    fetchMessages(activeChatId, oldestId);
  };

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
        const { is_answering: isAnsweringNow } = await response.json();
        // Skip if a stop already reloaded the chat
        if (!isAnsweringNow && isRemoteAnsweringRef.current) {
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
      setRejectedEdits([]);
      setEdits({});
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

  // Sending a message and uploading the context can both need the first chat
  const creatingChatRef = useRef<Promise<number> | null>(null);

  const ensureChat = (title: string) => {
    creatingChatRef.current ??= createChat(title).finally(() => {
      creatingChatRef.current = null;
    });
    return creatingChatRef.current;
  };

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

  // Targets the answer by id, in case another tab replaced it
  const requestStop = async (chatId: number, qaPairId: number) => {
    const response = await apiCall({
      method: "POST",
      path: `chats/${chatId}/stop?qa_pair_id=${qaPairId}`,
    });
    if (!response.ok) {
      throw new Error(`HTTP Error: ${response.status}`);
    }
    return Boolean((await response.json())["stopped"]);
  };

  const onStopFailed = async (chatId: number, error: unknown) => {
    console.error("Failed to stop the answer:", error);
    const isAnswerFailed =
      error instanceof ApiError && error.code === "answer_failed";
    if (!isMountedRef.current) {
      if (!isAnswerFailed) onErrorAfterLeaving(STOP_FAILED_AFTER_LEAVING);
      return;
    }
    if (!isAnswerFailed) {
      setErrorMessage("Failed to stop the answer. Please try again.");
      return;
    }

    const answerFailed =
      "The answer ended with an error and may not have been saved.";
    setErrorMessage(answerFailed);
    // An answer this view streams is reloaded once its stream ends
    if (isRemoteAnsweringRef.current) {
      await reloadMessages(chatId);
      // A failed reload replaces the message with its own
      setErrorMessage(answerFailed);
    }
  };

  const stopTurn = async (chatId: number, qaPairId: number) => {
    try {
      const stopped = await requestStop(chatId, qaPairId);
      // A new answer may have started while the stop was pending
      if (isRemoteAnsweringRef.current) {
        const reloaded = await reloadMessages(chatId);
        if (reloaded && !stopped && isRemoteAnsweringRef.current) {
          setErrorMessage(
            "A new answer is running. Press Stop again to stop it.",
          );
        }
      }
    } catch (error) {
      await onStopFailed(chatId, error);
    }
  };

  // The turn of a request whose response was lost, if the server saved it
  const findSavedTurn = (
    newestPage: QAPairEntity[] | null,
    prompt: string,
    { messages: before, qaPairId }: Snapshot,
  ) => {
    const newest = newestPage?.at(-1);
    if (
      newest?.question.content !== prompt ||
      before.some((m) => m.id === newest.id)
    )
      return undefined;
    // An edit or retry also removes its turn and the ones after it. If they are
    // still there, another tab sent the same question
    const removedTurns =
      qaPairId === undefined ||
      newestPage!.every((m) => m === newest || m.id < qaPairId);
    return removedTurns ? newest : undefined;
  };

  // Stops the answer of a view the user left, whose stream broke before it sent the
  // turn id. Returns false if the turn could not be found.
  const stopAfterLeaving = async (
    chatId: number,
    prompt: string,
    snapshot: Snapshot,
  ) => {
    let history;
    try {
      history = await requestHistory(chatId, null, QA_PAIR_LIMIT);
    } catch (error) {
      console.error("Failed to find the answer to stop:", error);
      return false;
    }
    const savedTurn = findSavedTurn(history.turns, prompt, snapshot);
    if (!savedTurn) return false;
    if (history.isAnswering) {
      await requestStop(chatId, savedTurn.id).catch((error) =>
        onStopFailed(chatId, error),
      );
    }
    return true;
  };

  const dropEdits = useCallback(
    (isDropped: (qaPairId: number) => boolean) =>
      setEdits((prev) =>
        Object.fromEntries(
          Object.entries(prev).filter(([id]) => !isDropped(Number(id))),
        ),
      ),
    [],
  );

  const onEditTextChange = useCallback(
    (qaPairId: number, text: string | null) => {
      if (text === null) dropEdits((id) => id === qaPairId);
      else setEdits((prev) => ({ ...prev, [qaPairId]: text }));
    },
    [dropEdits],
  );

  // Keeps a newer draft
  const restoreDraft = (prompt: string) =>
    setInputValue((current) => (current.trim() ? current : prompt));

  const onSendMessage = async (
    prompt: string,
    rollbackSnapshot?: Snapshot,
    request?: { method: "POST" | "PUT"; path: string; payload?: object },
    editedQaPairId?: number,
  ) => {
    if (!prompt.trim() || isAnswering) return;

    // Keep the draft on edit and retry
    if (!request) setInputValue("");
    // Edit and retry remove their turn and the ones after it, with their open edits.
    // The text of the edit being sent is handled on its own.
    const firstRemovedId = rollbackSnapshot?.qaPairId;
    const removedEdits = Object.fromEntries(
      Object.entries(edits).filter(
        ([id]) =>
          firstRemovedId !== undefined &&
          Number(id) >= firstRemovedId &&
          Number(id) !== editedQaPairId &&
          messages.some((m) => m.id === Number(id)),
      ),
    );
    const dropRemovedEdits = () =>
      dropEdits((id) => id in removedEdits || id === editedQaPairId);
    dropRemovedEdits();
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
    const snapshot: Snapshot = rollbackSnapshot ?? { messages: [] };
    const restoreSnapshot = () => {
      setMessages(() => snapshot.messages);
      setEdits((prev) => ({ ...prev, ...removedEdits }));
    };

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
          restoreDraft(prompt);
          return;
        }
        waited = true;
      }
      if (waited) {
        if (isRemoteAnsweringRef.current) {
          // Same as a 409: nothing is sent, the running answer is shown instead
          restoreDraft(prompt);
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
      if (!activeChatId) newChatId = await ensureChat(prompt);

      chatId = newChatId || activeChatId;
      streamChatIdRef.current = chatId;
      // Negative, so it can't be mistaken for a server id
      const tempQaId = -Date.now();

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
      if (!isMountedRef.current && !stopRequestedRef.current) {
        await streamReader.cancel();
        return;
      }

      let isStreamComplete = false;
      let hasEnded = false;
      let generationError: string | null = null;
      let actualQaPairId: number | null = null;
      let buffer = "";

      while (!isStreamComplete) {
        // Unmounted with a pending stop, which is sent once the turn id is known
        if (!isMountedRef.current && actualQaPairId !== null) {
          await streamReader.cancel();
          return;
        }
        const { value, done } = await streamReader.read();
        isStreamComplete = done;

        if (value) {
          buffer += textDecoder.decode(value, { stream: true });
          const { payloads, rest } = readStreamLines(buffer);
          buffer = rest;

          for (const line of payloads) {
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
                  onStopFailed(chatId!, error),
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
      if (!isMountedRef.current) {
        // The user opened another chat. An accepted answer is left to the server,
        // unless Stop was pressed before the stream could tell which turn to stop
        if (
          chatId &&
          stopRequestedRef.current &&
          streamQaPairIdRef.current === null
        ) {
          if (await stopAfterLeaving(chatId, prompt, snapshot)) return;
          if (accepted) onErrorAfterLeaving(STOP_FAILED_AFTER_LEAVING);
        }
        if (accepted) return;
        console.error("Failed to send after leaving the chat:", error);
        // A retry has no new text, its question is still in the chat
        const isRetry = request && editedQaPairId === undefined;
        if (!isRetry) restoreDraft(prompt);
        onErrorAfterLeaving("A message in another chat failed to send.");
        return;
      }

      // Deleting the active chat keeps this view mounted. A late failure must not
      // restore the deleted chat's turns or text. A chat this send has just
      // created may not be active yet.
      const openChatId = activeChatIdRef.current;
      if (openChatId !== chatId && (activeChatId || openChatId)) return;

      // Stop was pressed before the stream could tell which turn to stop
      const stopSavedTurn = async (savedTurn: QAPairEntity | undefined) => {
        if (
          savedTurn &&
          stopRequestedRef.current &&
          streamQaPairIdRef.current === null &&
          isRemoteAnsweringRef.current
        )
          await stopTurn(chatId!, savedTurn.id);
      };

      console.error("Error during message streaming:", error);

      if (error instanceof ApiError && error.status === 409 && chatId) {
        // The chat already has an answer running that this view did not start.
        // Nothing was sent; show that answer so it can be stopped
        restoreSnapshot();
        restoreDraft(prompt);
        setErrorMessage("An answer is still being generated in this chat.");
        await reloadMessages(chatId);
      } else if (accepted && chatId) {
        // The answer keeps running on the server; show the chat as it is there
        setErrorMessage(
          "Lost the connection to the answer. Reloading the chat.",
        );
        const newestPage = await reloadMessages(chatId);
        await stopSavedTurn(findSavedTurn(newestPage, prompt, snapshot));
      } else if (
        error instanceof ApiError &&
        error.status === 404 &&
        request &&
        chatId
      ) {
        // Another tab already replaced or removed this turn. The snapshot may be
        // stale, but it has no unsent turn if the reload fails too
        restoreSnapshot();
        if (editedQaPairId !== undefined) {
          const rejected = { id: Date.now(), text: prompt };
          setRejectedEdits((prev) => [rejected, ...prev]);
        }
        setErrorMessage(
          "This message was changed or removed elsewhere. Reloading the chat.",
        );
        await reloadMessages(chatId, snapshot.messages.length);
      } else {
        const sendFailed = "Failed to send the message. Please try again.";
        restoreSnapshot();
        // An edit's text goes back into its own edit box, and a retry has no new text
        if (editedQaPairId !== undefined) {
          setEdits((prev) => ({ ...prev, [editedQaPairId]: prompt }));
        } else if (!request) {
          restoreDraft(prompt);
        }
        setErrorMessage(sendFailed);
        if (!chatId) return;

        // The server may have saved the turn before the connection dropped
        const newestPage = await reloadMessages(
          chatId,
          snapshot.messages.length + 1,
        );
        const savedTurn = findSavedTurn(newestPage, prompt, snapshot);
        // The draft belongs to another chat by now
        if (!isMountedRef.current) {
          await stopSavedTurn(savedTurn);
          return;
        }

        if (!savedTurn) {
          // A failed reload replaces the message with its own
          setErrorMessage(sendFailed);
          return;
        }
        dropRemovedEdits();
        if (!request) {
          setInputValue((current) => (current === prompt ? "" : current));
        }
        setErrorMessage(
          "Lost the connection to the answer. Reloading the chat.",
        );
        await stopSavedTurn(savedTurn);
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
    let qaPairId = streamChatIdRef.current
      ? streamQaPairIdRef.current
      : (messages[messages.length - 1]?.id ?? null);
    if (qaPairId === null && !streamChatIdRef.current) {
      // Another tab started the first answer while the empty history was loading
      const newestPage = await reloadMessages(chatId);
      if (!isRemoteAnsweringRef.current) return;
      qaPairId = newestPage?.at(-1)?.id ?? null;
    }
    if (qaPairId === null) return;

    await stopTurn(chatId, qaPairId);
  };

  const onEditMessage = async (question: QuestionEntity, newText: string) => {
    // During a reload the turns about to be removed may not be the server's
    if (isAnswering || pendingReloadRef.current) return;
    const qaPairId = messages.find((m) => m.question.id === question.id)?.id;
    if (qaPairId === undefined) return;

    // Drop pending history loads
    fetchGenerationRef.current += 1;
    setLoading(false);

    const snapshot: Snapshot = { messages: [], qaPairId };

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
      qaPairId,
    );
  };

  const onRetryMessage = async (question: QuestionEntity) => {
    if (isAnswering || pendingReloadRef.current) return;
    const qaPairId = messages.find((m) => m.question.id === question.id)?.id;
    if (qaPairId === undefined) return;

    // Drop pending history loads
    fetchGenerationRef.current += 1;
    setLoading(false);

    const snapshot: Snapshot = { messages: [], qaPairId };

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
        newChatId = await ensureChat("Debugging in " + currentPageName);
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

  // Edits whose turn the reload did not bring back, so they have no edit box
  const lostEdits = isReloading
    ? []
    : Object.entries(edits).filter(
        ([id]) => !messages.some((m) => m.id === Number(id)),
      );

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
          actionsDisabled={isAnswering || isReloading}
          onEditMessage={onEditMessage}
          onRetryMessage={onRetryMessage}
          edits={edits}
          onEditTextChange={onEditTextChange}
          isLoadingOlder={loading}
          hasMoreOlder={hasMoreOlder}
          onLoadOlder={onLoadOlder}
        />
      )}
      {rejectedEdits.length + lostEdits.length > 0 && (
        <Box sx={{ flexShrink: 0, maxHeight: "40%", overflowY: "auto" }}>
          {lostEdits.map(([id, text]) => (
            <RejectedEdit
              key={`turn-${id}`}
              text={text}
              onDismiss={() => onEditTextChange(Number(id), null)}
            />
          ))}
          {rejectedEdits.map(({ id, text }) => (
            <RejectedEdit
              key={id}
              text={text}
              onDismiss={() =>
                setRejectedEdits((prev) => prev.filter((e) => e.id !== id))
              }
            />
          ))}
        </Box>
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
