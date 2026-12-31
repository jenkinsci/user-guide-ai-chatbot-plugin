import { useState, useRef, useCallback, useEffect, useMemo } from "react";
import { ChatEntity } from "../../../models/models";
import { apiCall } from "../../../api/api";
import {
  CHAT_PAGE_LIMIT,
  initialChatHistoryState,
  isAbortError,
  isChatApiItem,
  mergeUniqueById,
  planPrefixRequests,
  selectDisplayedChats,
  type ChatApiItem,
  type ChatHistoryState,
} from "./chatHistoryState";

interface UseChatHistoryOptions {
  onChatDeleted: (chatId: number) => void;
}

function toChatEntities(items: ChatApiItem[]): ChatEntity[] {
  return items.map((el) => new ChatEntity(el));
}

export function useChatHistory({ onChatDeleted }: UseChatHistoryOptions) {
  const [state, setState] = useState<ChatHistoryState>(initialChatHistoryState);

  const stateRef = useRef<ChatHistoryState>(state);
  const generationRef = useRef(0);
  const activeFetchIdRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const inFlightAppendRef = useRef(false);
  const activeMutationsRef = useRef<Set<number>>(new Set());
  const mutationSeqRef = useRef(0);
  const unmountedRef = useRef(false);
  const beforeCommitRefreshRef = useRef<(() => void) | null>(null);

  const commitState = useCallback(
    (updater: (prev: ChatHistoryState) => ChatHistoryState) => {
      setState((prev) => {
        const next = updater(prev);
        stateRef.current = next;
        return next;
      });
    },
    [],
  );

  const abortActiveFetch = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    inFlightAppendRef.current = false;
  }, []);

  const invalidateInFlightFetches = useCallback(() => {
    generationRef.current += 1;
    abortActiveFetch();
  }, [abortActiveFetch]);

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      unmountedRef.current = true;
      generationRef.current += 1;
      abortActiveFetch();
    };
  }, [abortActiveFetch]);

  const registerBeforeCommitRefresh = useCallback((cb: (() => void) | null) => {
    beforeCommitRefreshRef.current = cb;
  }, []);

  const loadInitial = useCallback(
    async (isRetry = false) => {
      const current = stateRef.current;
      if (!isRetry && (current.hasLoadedOnce || current.hasInitialLoadFailed)) {
        return;
      }
      if (!isRetry && inFlightAppendRef.current) return;

      invalidateInFlightFetches();
      const gen = generationRef.current;
      const fetchId = ++activeFetchIdRef.current;
      const controller = new AbortController();
      abortControllerRef.current = controller;
      inFlightAppendRef.current = true;

      commitState((prev) => ({
        ...prev,
        isLoading: true,
        ...(isRetry ? { hasInitialLoadFailed: false, errorMessage: null } : {}),
      }));

      try {
        const response = await apiCall({
          method: "GET",
          path: `chats?limit=${CHAT_PAGE_LIMIT}&offset=0`,
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(`HTTP Error: ${response.status}`);
        }

        const data = (await response.json()) as { items?: ChatApiItem[] };
        if (
          unmountedRef.current ||
          gen !== generationRef.current ||
          fetchId !== activeFetchIdRef.current
        ) {
          return;
        }

        const rawItems = data.items ?? [];
        const newChats = toChatEntities(rawItems);
        const hasMore = rawItems.length === CHAT_PAGE_LIMIT;

        commitState((prev) => {
          const nextLocalCreated = new Map(prev.localCreated);
          const nextOptimisticRenames = new Map(prev.optimisticRenames);
          const nextDeletedIds = new Set(prev.deletedIds);
          for (const id of Array.from(nextLocalCreated.keys())) {
            if (!prev.pendingRowOps.has(id)) nextLocalCreated.delete(id);
          }
          for (const id of Array.from(nextOptimisticRenames.keys())) {
            if (!prev.pendingRowOps.has(id)) nextOptimisticRenames.delete(id);
          }
          for (const id of Array.from(nextDeletedIds)) {
            if (!prev.pendingDeletes.has(id)) nextDeletedIds.delete(id);
          }

          return {
            ...prev,
            serverChats: mergeUniqueById([], newChats),
            localCreated: nextLocalCreated,
            optimisticRenames: nextOptimisticRenames,
            deletedIds: nextDeletedIds,
            serverOffset: rawItems.length,
            hasMore,
            hasLoadedOnce: true,
            isLoading: false,
            isRefreshing: false,
            needsReconcile: false,
            hasInitialLoadFailed: false,
            hasRefreshFailed: false,
          };
        });
      } catch (error) {
        if (
          isAbortError(error) ||
          unmountedRef.current ||
          gen !== generationRef.current ||
          fetchId !== activeFetchIdRef.current
        ) {
          return;
        }
        console.error("Failed to load chat history:", error);
        commitState((prev) => ({
          ...prev,
          isLoading: false,
          hasInitialLoadFailed: true,
          errorMessage: "Failed to load chat history. Please try again later.",
        }));
      } finally {
        if (
          !unmountedRef.current &&
          gen === generationRef.current &&
          fetchId === activeFetchIdRef.current
        ) {
          inFlightAppendRef.current = false;
          abortControllerRef.current = null;
          commitState((prev) =>
            prev.isLoading ? { ...prev, isLoading: false } : prev,
          );
        }
      }
    },
    [commitState, invalidateInFlightFetches],
  );

  const loadNextPage = useCallback(async () => {
    const current = stateRef.current;
    if (
      inFlightAppendRef.current ||
      !current.hasLoadedOnce ||
      !current.hasMore ||
      current.isLoading ||
      current.isRefreshing ||
      current.needsReconcile ||
      current.hasInitialLoadFailed ||
      current.hasRefreshFailed
    ) {
      return;
    }

    const gen = generationRef.current;
    const fetchId = ++activeFetchIdRef.current;
    const requestOffset = current.serverOffset;
    const controller = new AbortController();
    abortControllerRef.current = controller;
    inFlightAppendRef.current = true;

    commitState((prev) => ({ ...prev, isLoading: true }));

    try {
      const response = await apiCall({
        method: "GET",
        path: `chats?limit=${CHAT_PAGE_LIMIT}&offset=${requestOffset}`,
        signal: controller.signal,
      });

      if (!response.ok) {
        throw new Error(`HTTP Error: ${response.status}`);
      }

      const data = (await response.json()) as { items?: ChatApiItem[] };
      if (
        unmountedRef.current ||
        gen !== generationRef.current ||
        fetchId !== activeFetchIdRef.current
      ) {
        return;
      }

      const rawItems = data.items ?? [];
      const newChats = toChatEntities(rawItems);
      const hasMore = rawItems.length === CHAT_PAGE_LIMIT;

      commitState((prev) => ({
        ...prev,
        serverChats: mergeUniqueById(prev.serverChats, newChats),
        serverOffset: requestOffset + rawItems.length,
        hasMore,
        isLoading: false,
      }));
    } catch (error) {
      if (
        isAbortError(error) ||
        unmountedRef.current ||
        gen !== generationRef.current ||
        fetchId !== activeFetchIdRef.current
      ) {
        return;
      }
      console.error("Failed to load chat history:", error);
      commitState((prev) => ({
        ...prev,
        isLoading: false,
        errorMessage: "Failed to load chat history. Please try again later.",
      }));
    } finally {
      if (
        !unmountedRef.current &&
        gen === generationRef.current &&
        fetchId === activeFetchIdRef.current
      ) {
        inFlightAppendRef.current = false;
        abortControllerRef.current = null;
        commitState((prev) =>
          prev.isLoading ? { ...prev, isLoading: false } : prev,
        );
      }
    }
  }, [commitState]);

  const reconcilePrefix = useCallback(async () => {
    const current = stateRef.current;
    if (!current.hasLoadedOnce || unmountedRef.current) return;

    invalidateInFlightFetches();
    const gen = generationRef.current;
    const fetchId = ++activeFetchIdRef.current;
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const targetCount = Math.max(CHAT_PAGE_LIMIT, current.serverOffset);
    const plan = planPrefixRequests(targetCount);

    commitState((prev) => ({
      ...prev,
      isRefreshing: true,
      isLoading: false,
      hasRefreshFailed: false,
      needsReconcile: true,
    }));

    try {
      const collected: ChatEntity[] = [];
      let rawTotalFetched = 0;
      let hasMore = false;

      for (const page of plan) {
        const response = await apiCall({
          method: "GET",
          path: `chats?limit=${page.limit}&offset=${page.offset}`,
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(`HTTP Error: ${response.status}`);
        }

        const data = (await response.json()) as { items?: ChatApiItem[] };
        if (
          unmountedRef.current ||
          gen !== generationRef.current ||
          fetchId !== activeFetchIdRef.current
        ) {
          return;
        }

        const rawItems = data.items ?? [];
        collected.push(...toChatEntities(rawItems));
        rawTotalFetched += rawItems.length;

        if (rawItems.length < page.limit) {
          hasMore = false;
          break;
        }
        hasMore = true;
      }

      if (
        unmountedRef.current ||
        gen !== generationRef.current ||
        fetchId !== activeFetchIdRef.current
      ) {
        return;
      }

      // Re-capture visible anchor right before committing so any scroll performed
      // while the refresh was in flight is respected.
      beforeCommitRefreshRef.current?.();

      commitState((prev) => {
        const nextLocalCreated = new Map(prev.localCreated);
        const nextOptimisticRenames = new Map(prev.optimisticRenames);
        const nextDeletedIds = new Set(prev.deletedIds);

        for (const id of Array.from(nextLocalCreated.keys())) {
          if (!prev.pendingRowOps.has(id)) nextLocalCreated.delete(id);
        }
        for (const id of Array.from(nextOptimisticRenames.keys())) {
          if (!prev.pendingRowOps.has(id)) nextOptimisticRenames.delete(id);
        }
        for (const id of Array.from(nextDeletedIds)) {
          if (!prev.pendingDeletes.has(id)) nextDeletedIds.delete(id);
        }

        return {
          ...prev,
          serverChats: mergeUniqueById([], collected),
          localCreated: nextLocalCreated,
          optimisticRenames: nextOptimisticRenames,
          deletedIds: nextDeletedIds,
          serverOffset: rawTotalFetched,
          hasMore,
          isRefreshing: false,
          isLoading: false,
          needsReconcile: false,
          hasRefreshFailed: false,
        };
      });
    } catch (error) {
      if (
        isAbortError(error) ||
        unmountedRef.current ||
        gen !== generationRef.current ||
        fetchId !== activeFetchIdRef.current
      ) {
        return;
      }
      console.error("Failed to refresh chat history:", error);
      commitState((prev) => ({
        ...prev,
        isRefreshing: false,
        isLoading: false,
        needsReconcile: true,
        hasRefreshFailed: true,
        errorMessage: "Failed to refresh chat history. Please retry.",
      }));
    } finally {
      if (
        !unmountedRef.current &&
        gen === generationRef.current &&
        fetchId === activeFetchIdRef.current
      ) {
        abortControllerRef.current = null;
        commitState((prev) =>
          prev.isRefreshing ? { ...prev, isRefreshing: false } : prev,
        );
      }
    }
  }, [commitState, invalidateInFlightFetches]);

  const retryRefresh = useCallback(async () => {
    commitState((prev) => ({ ...prev, errorMessage: null }));
    await reconcilePrefix();
  }, [commitState, reconcilePrefix]);

  const handleChatCreated = useCallback(
    (chat: ChatEntity) => {
      const current = stateRef.current;

      if (!current.hasLoadedOnce) {
        commitState((prev) => {
          const nextLocalCreated = new Map(prev.localCreated);
          nextLocalCreated.set(chat.id, chat);
          return { ...prev, localCreated: nextLocalCreated };
        });
        return;
      }

      if (
        !current.hasMore &&
        !current.needsReconcile &&
        !current.hasRefreshFailed &&
        activeMutationsRef.current.size === 0
      ) {
        beforeCommitRefreshRef.current?.();
        commitState((prev) => {
          const nextServerChats = mergeUniqueById(prev.serverChats, [chat]);
          const nextLocalCreated = new Map(prev.localCreated);
          nextLocalCreated.delete(chat.id);
          const nextDeletedIds = new Set(prev.deletedIds);
          nextDeletedIds.delete(chat.id);
          return {
            ...prev,
            serverChats: nextServerChats,
            localCreated: nextLocalCreated,
            deletedIds: nextDeletedIds,
            serverOffset: nextServerChats.length,
          };
        });
        return;
      }

      invalidateInFlightFetches();
      beforeCommitRefreshRef.current?.();
      commitState((prev) => {
        const nextLocalCreated = new Map(prev.localCreated);
        nextLocalCreated.set(chat.id, chat);
        const nextDeletedIds = new Set(prev.deletedIds);
        nextDeletedIds.delete(chat.id);
        return {
          ...prev,
          localCreated: nextLocalCreated,
          deletedIds: nextDeletedIds,
          isLoading: false,
          needsReconcile: true,
        };
      });

      if (activeMutationsRef.current.size === 0) {
        void reconcilePrefix();
      }
    },
    [commitState, invalidateInFlightFetches, reconcilePrefix],
  );

  const deleteChat = useCallback(
    async (chatId: number) => {
      const current = stateRef.current;
      if (current.pendingRowOps.has(chatId)) return;

      const mutationId = ++mutationSeqRef.current;
      activeMutationsRef.current.add(mutationId);
      const shouldReconcile =
        current.hasLoadedOnce &&
        (current.hasMore ||
          current.needsReconcile ||
          current.hasRefreshFailed ||
          current.isRefreshing);

      invalidateInFlightFetches();

      commitState((prev) => {
        const nextPendingDeletes = new Set(prev.pendingDeletes);
        nextPendingDeletes.add(chatId);
        const nextPendingRowOps = new Set(prev.pendingRowOps);
        nextPendingRowOps.add(chatId);
        return {
          ...prev,
          pendingDeletes: nextPendingDeletes,
          pendingRowOps: nextPendingRowOps,
          isLoading: false,
          isRefreshing: false,
          needsReconcile: shouldReconcile ? true : prev.needsReconcile,
        };
      });

      try {
        await apiCall({
          method: "DELETE",
          path: `chats/${chatId}`,
        });

        activeMutationsRef.current.delete(mutationId);
        onChatDeleted(chatId);

        const afterSuccess = stateRef.current;
        const canSettleLocally =
          !afterSuccess.hasMore &&
          !afterSuccess.needsReconcile &&
          !afterSuccess.hasRefreshFailed &&
          activeMutationsRef.current.size === 0;

        commitState((prev) => {
          const nextPendingDeletes = new Set(prev.pendingDeletes);
          nextPendingDeletes.delete(chatId);
          const nextPendingRowOps = new Set(prev.pendingRowOps);
          nextPendingRowOps.delete(chatId);
          const nextOptimisticRenames = new Map(prev.optimisticRenames);
          nextOptimisticRenames.delete(chatId);
          const nextLocalCreated = new Map(prev.localCreated);
          nextLocalCreated.delete(chatId);

          if (canSettleLocally) {
            const nextServerChats = prev.serverChats.filter(
              (c) => c.id !== chatId,
            );
            const nextDeletedIds = new Set(prev.deletedIds);
            nextDeletedIds.delete(chatId);
            return {
              ...prev,
              serverChats: nextServerChats,
              serverOffset: nextServerChats.length,
              localCreated: nextLocalCreated,
              optimisticRenames: nextOptimisticRenames,
              pendingDeletes: nextPendingDeletes,
              pendingRowOps: nextPendingRowOps,
              deletedIds: nextDeletedIds,
            };
          }

          const nextDeletedIds = new Set(prev.deletedIds);
          nextDeletedIds.add(chatId);
          return {
            ...prev,
            localCreated: nextLocalCreated,
            optimisticRenames: nextOptimisticRenames,
            pendingDeletes: nextPendingDeletes,
            pendingRowOps: nextPendingRowOps,
            deletedIds: nextDeletedIds,
            needsReconcile: true,
          };
        });

        if (
          !canSettleLocally &&
          stateRef.current.needsReconcile &&
          activeMutationsRef.current.size === 0
        ) {
          await reconcilePrefix();
        }
      } catch (error) {
        activeMutationsRef.current.delete(mutationId);
        console.error(`Failed to delete chat with ID ${chatId}:`, error);

        commitState((prev) => {
          const nextPendingDeletes = new Set(prev.pendingDeletes);
          nextPendingDeletes.delete(chatId);
          const nextPendingRowOps = new Set(prev.pendingRowOps);
          nextPendingRowOps.delete(chatId);
          return {
            ...prev,
            pendingDeletes: nextPendingDeletes,
            pendingRowOps: nextPendingRowOps,
            errorMessage: "Unable to delete the chat. It has been restored.",
          };
        });

        if (
          stateRef.current.needsReconcile &&
          activeMutationsRef.current.size === 0
        ) {
          await reconcilePrefix();
        }
      }
    },
    [commitState, invalidateInFlightFetches, onChatDeleted, reconcilePrefix],
  );

  const renameChat = useCallback(
    async (chatId: number, newTitle: string) => {
      const current = stateRef.current;
      if (current.pendingRowOps.has(chatId)) return;

      const displayed = selectDisplayedChats(current);
      const originalChat = displayed.find((chat) => chat.id === chatId);
      if (!originalChat) return;

      const mutationId = ++mutationSeqRef.current;
      activeMutationsRef.current.add(mutationId);
      const shouldReconcile =
        current.hasLoadedOnce &&
        (current.hasMore ||
          current.needsReconcile ||
          current.hasRefreshFailed ||
          current.isRefreshing);

      invalidateInFlightFetches();

      const optimisticChat = new ChatEntity({
        id: originalChat.id,
        user_id: originalChat.userId,
        title: newTitle,
        created_at: originalChat.createdAt.toISOString(),
        updated_at: new Date().toISOString(),
      });

      commitState((prev) => {
        const nextRenames = new Map(prev.optimisticRenames);
        nextRenames.set(chatId, optimisticChat);
        const nextPendingRowOps = new Set(prev.pendingRowOps);
        nextPendingRowOps.add(chatId);
        return {
          ...prev,
          optimisticRenames: nextRenames,
          pendingRowOps: nextPendingRowOps,
          isLoading: false,
          isRefreshing: false,
          needsReconcile: shouldReconcile ? true : prev.needsReconcile,
        };
      });

      try {
        const response = await apiCall({
          method: "PUT",
          path: `chats/${chatId}/title`,
          payload: { new_title: newTitle },
        });

        let authoritativeChat: ChatEntity = optimisticChat;
        try {
          const text = await response.text();
          if (text) {
            const parsed: unknown = JSON.parse(text);
            if (isChatApiItem(parsed)) {
              authoritativeChat = new ChatEntity(parsed);
            }
          }
        } catch {
          // Keep optimisticChat if response body is empty or non-JSON.
        }

        activeMutationsRef.current.delete(mutationId);

        const afterSuccess = stateRef.current;
        const canSettleLocally =
          !afterSuccess.hasMore &&
          !afterSuccess.needsReconcile &&
          !afterSuccess.hasRefreshFailed &&
          activeMutationsRef.current.size === 0;

        commitState((prev) => {
          const nextPendingRowOps = new Set(prev.pendingRowOps);
          nextPendingRowOps.delete(chatId);
          const nextRenames = new Map(prev.optimisticRenames);

          if (canSettleLocally) {
            nextRenames.delete(chatId);
            const nextServerChats = mergeUniqueById(prev.serverChats, [
              authoritativeChat,
            ]);
            return {
              ...prev,
              serverChats: nextServerChats,
              serverOffset: nextServerChats.length,
              optimisticRenames: nextRenames,
              pendingRowOps: nextPendingRowOps,
            };
          }

          nextRenames.set(chatId, authoritativeChat);
          return {
            ...prev,
            optimisticRenames: nextRenames,
            pendingRowOps: nextPendingRowOps,
            needsReconcile: true,
          };
        });

        if (
          !canSettleLocally &&
          stateRef.current.needsReconcile &&
          activeMutationsRef.current.size === 0
        ) {
          await reconcilePrefix();
        }
      } catch (error) {
        activeMutationsRef.current.delete(mutationId);
        console.error(`Failed to update title for chat ID ${chatId}:`, error);

        commitState((prev) => {
          const nextRenames = new Map(prev.optimisticRenames);
          nextRenames.delete(chatId);
          const nextPendingRowOps = new Set(prev.pendingRowOps);
          nextPendingRowOps.delete(chatId);
          return {
            ...prev,
            optimisticRenames: nextRenames,
            pendingRowOps: nextPendingRowOps,
            errorMessage:
              "Failed to rename the chat. The original title was restored.",
          };
        });

        if (
          stateRef.current.needsReconcile &&
          activeMutationsRef.current.size === 0
        ) {
          await reconcilePrefix();
        }
      }
    },
    [commitState, invalidateInFlightFetches, reconcilePrefix],
  );

  const clearError = useCallback(() => {
    commitState((prev) => ({ ...prev, errorMessage: null }));
  }, [commitState]);

  const chats = useMemo(() => selectDisplayedChats(state), [state]);

  return {
    chats,
    isLoading: state.isLoading,
    isRefreshing: state.isRefreshing,
    hasMore: state.hasMore,
    hasLoadedOnce: state.hasLoadedOnce,
    needsReconcile: state.needsReconcile,
    hasInitialLoadFailed: state.hasInitialLoadFailed,
    hasRefreshFailed: state.hasRefreshFailed,
    errorMessage: state.errorMessage,
    pendingRowOps: state.pendingRowOps,
    loadInitial,
    loadNextPage,
    retryRefresh,
    handleChatCreated,
    deleteChat,
    renameChat,
    clearError,
    registerBeforeCommitRefresh,
  };
}
