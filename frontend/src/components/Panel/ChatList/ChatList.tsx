import { useEffect, useLayoutEffect, useRef, useCallback } from "react";
import {
  Box,
  Typography,
  List,
  Button,
  Divider,
  CircularProgress,
} from "@mui/material";
import type { ChatEntity } from "../../../models/models";
import { customScrollbar } from "../../../theme/scrollBarStyles";
import ChatListItem from "./ChatListItem";
import ErrorBanner from "../../ErrorBanner";

interface AnchorEntry {
  id: number;
  offsetTop: number;
}

interface PendingAnchor {
  entries: AnchorEntry[];
  excludeId?: number;
}

interface ChatListProps {
  open: boolean;
  activeChatId?: number | null;
  onSelectChat: (session: ChatEntity) => void;
  onNewChat: () => void;
  chats: ChatEntity[];
  isLoading: boolean;
  isRefreshing: boolean;
  hasMore: boolean;
  hasLoadedOnce: boolean;
  needsReconcile: boolean;
  hasInitialLoadFailed: boolean;
  hasRefreshFailed: boolean;
  errorMessage: string | null;
  pendingRowOps: Set<number>;
  onLoadInitial: (isRetry?: boolean) => Promise<void>;
  onLoadNextPage: () => Promise<void>;
  onRetryRefresh: () => Promise<void>;
  onDeleteChat: (chatId: number) => Promise<void>;
  onEditChatTitle: (chatId: number, newTitle: string) => Promise<void>;
  onClearError: () => void;
  registerBeforeCommitRefresh: (cb: (() => void) | null) => void;
}

function formatRelativeDate(date: Date) {
  const now = new Date();
  const isToday = date.toDateString() === now.toDateString();

  if (isToday) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  return date.toLocaleDateString([], { day: "2-digit", month: "2-digit" });
}

export default function ChatList({
  open,
  activeChatId,
  onSelectChat,
  onNewChat,
  chats,
  isLoading,
  isRefreshing,
  hasMore,
  hasLoadedOnce,
  needsReconcile,
  hasInitialLoadFailed,
  hasRefreshFailed,
  errorMessage,
  pendingRowOps,
  onLoadInitial,
  onLoadNextPage,
  onRetryRefresh,
  onDeleteChat,
  onEditChatTitle,
  onClearError,
  registerBeforeCommitRefresh,
}: ChatListProps) {
  const listRef = useRef<HTMLUListElement | null>(null);
  const pendingAnchorRef = useRef<PendingAnchor | null>(null);
  const lastVisibleAnchorRef = useRef<AnchorEntry[] | null>(null);
  const prevOpenRef = useRef(open);
  const openRef = useRef(open);

  const measureVisibleEntries = useCallback(
    (allowAtTop: boolean): AnchorEntry[] | null => {
      const listEl = listRef.current;
      if (!listEl || listEl.clientHeight <= 0) return null;
      if (!allowAtTop && listEl.scrollTop <= 1) return null;

      const listRect = listEl.getBoundingClientRect();
      const items = listEl.querySelectorAll<HTMLElement>("[data-chat-id]");
      const entries: AnchorEntry[] = [];

      for (const item of items) {
        const idAttr = item.getAttribute("data-chat-id");
        if (!idAttr) continue;
        const id = Number(idAttr);
        if (Number.isNaN(id)) continue;

        const rect = item.getBoundingClientRect();
        // Record rows intersecting the visible scroll viewport, top-to-bottom.
        if (rect.bottom > listRect.top && rect.top < listRect.bottom) {
          entries.push({ id, offsetTop: rect.top - listRect.top });
        }
      }

      return entries.length > 0 ? entries : null;
    },
    [],
  );

  const captureAnchor = useCallback(
    (excludeId?: number) => {
      if (!openRef.current) {
        if (
          lastVisibleAnchorRef.current &&
          lastVisibleAnchorRef.current.length > 0
        ) {
          pendingAnchorRef.current = {
            entries: lastVisibleAnchorRef.current,
            excludeId,
          };
        }
        return;
      }

      const entries = measureVisibleEntries(excludeId !== undefined);
      if (entries) {
        pendingAnchorRef.current = { entries, excludeId };
        if (excludeId === undefined) {
          lastVisibleAnchorRef.current = entries;
        }
      }
    },
    [measureVisibleEntries],
  );

  useEffect(() => {
    registerBeforeCommitRefresh(() => captureAnchor());
    return () => {
      registerBeforeCommitRefresh(null);
    };
  }, [captureAnchor, registerBeforeCommitRefresh]);

  useLayoutEffect(() => {
    const wasOpen = prevOpenRef.current;
    prevOpenRef.current = open;
    openRef.current = open;

    if (wasOpen && !open) {
      lastVisibleAnchorRef.current = measureVisibleEntries(false);
      return;
    }

    if (!open) return;

    const pending = pendingAnchorRef.current;
    if (!pending) return;

    const listEl = listRef.current;
    if (!listEl || listEl.clientHeight <= 0) return;

    pendingAnchorRef.current = null;
    const listRect = listEl.getBoundingClientRect();

    for (const entry of pending.entries) {
      if (pending.excludeId !== undefined && entry.id === pending.excludeId) {
        continue;
      }
      const target = listEl.querySelector<HTMLElement>(
        `[data-chat-id="${entry.id}"]`,
      );
      if (!target) continue;

      const newOffsetTop = target.getBoundingClientRect().top - listRect.top;
      const delta = newOffsetTop - entry.offsetTop;
      if (Math.abs(delta) > 0.5) {
        const maxScroll = Math.max(0, listEl.scrollHeight - listEl.clientHeight);
        listEl.scrollTop = Math.min(
          maxScroll,
          Math.max(0, listEl.scrollTop + delta),
        );
      }
      break;
    }

    lastVisibleAnchorRef.current = measureVisibleEntries(false);
  }, [chats, open, measureVisibleEntries]);

  useEffect(() => {
    if (open && !hasLoadedOnce && !hasInitialLoadFailed) {
      void onLoadInitial();
    }
  }, [open, hasLoadedOnce, hasInitialLoadFailed, onLoadInitial]);

  useEffect(() => {
    if (
      !open ||
      !hasLoadedOnce ||
      !hasMore ||
      needsReconcile ||
      isLoading ||
      isRefreshing ||
      hasInitialLoadFailed ||
      hasRefreshFailed
    ) {
      return;
    }
    const listEl = listRef.current;
    if (!listEl || listEl.clientHeight <= 0) return;
    if (listEl.scrollHeight <= listEl.clientHeight + 50) {
      void onLoadNextPage();
    }
  }, [
    open,
    chats.length,
    hasLoadedOnce,
    hasMore,
    needsReconcile,
    isLoading,
    isRefreshing,
    hasInitialLoadFailed,
    hasRefreshFailed,
    onLoadNextPage,
  ]);

  const handleScroll = (event: React.UIEvent<HTMLUListElement>) => {
    const listElement = event.currentTarget;

    if (listElement.scrollTop <= 1) {
      lastVisibleAnchorRef.current = null;
    }

    const isNearBottom =
      listElement.scrollHeight - listElement.scrollTop <=
      listElement.clientHeight + 50;

    if (
      isNearBottom &&
      hasMore &&
      !needsReconcile &&
      !isLoading &&
      !isRefreshing &&
      !hasInitialLoadFailed &&
      !hasRefreshFailed
    ) {
      void onLoadNextPage();
    }
  };

  const handleDeleteWithAnchor = (chatId: number) => {
    captureAnchor(chatId);
    void onDeleteChat(chatId);
  };

  const handleEditWithAnchor = (chatId: number, newTitle: string) => {
    captureAnchor(chatId);
    void onEditChatTitle(chatId, newTitle);
  };

  return (
    <Box
      sx={{
        position: "absolute",
        inset: 0,
        bgcolor: "background.paper",
        display: "flex",
        flexDirection: "column",
        transform: open ? "translateX(0)" : "translateX(-100%)",
        transition: (theme) =>
          theme.transitions.create("transform", {
            duration: theme.transitions.duration.short,
          }),
        zIndex: 2,
      }}
    >
      <Box sx={{ px: 1.5, pt: 1.5, pb: 1 }}>
        <Button
          title="Create Chat History Item"
          data-cy="create-chat-history-item"
          fullWidth
          size="medium"
          variant="contained"
          onClick={onNewChat}
          sx={{ textTransform: "none", borderRadius: 2 }}
        >
          New Chat
        </Button>
      </Box>

      <Divider />

      <List
        ref={listRef}
        dense
        onScroll={handleScroll}
        sx={(theme) => ({
          flex: 1,
          overflowY: "auto",
          overflowAnchor: "none",
          scrollbarGutter: "stable",
          py: 0.5,
          ...customScrollbar(theme),
        })}
      >
        {hasInitialLoadFailed && chats.length === 0 ? (
          <Box
            sx={{
              px: 2,
              py: 3,
              textAlign: "center",
              display: "flex",
              flexDirection: "column",
              gap: 2,
              alignItems: "center",
            }}
          >
            <Typography variant="caption" color="error">
              Unable to load history.
            </Typography>
            <Button
              size="small"
              variant="outlined"
              onClick={() => void onLoadInitial(true)}
              disabled={isLoading}
            >
              Retry
            </Button>
          </Box>
        ) : chats.length === 0 && !isLoading && !isRefreshing ? (
          <Box sx={{ px: 2, py: 3, textAlign: "center" }}>
            <Typography variant="caption" color="text.secondary">
              No saved conversations
            </Typography>
          </Box>
        ) : (
          chats.map((chat) => {
            const isActive = chat.id === activeChatId;

            return (
              <ChatListItem
                key={chat.id}
                chat={chat}
                formattedDate={formatRelativeDate(chat.updatedAt)}
                isActive={isActive}
                isBusy={pendingRowOps.has(chat.id)}
                onSelectChat={onSelectChat}
                onDeleteChat={handleDeleteWithAnchor}
                onEditChatTitle={handleEditWithAnchor}
              />
            );
          })
        )}

        {hasRefreshFailed && (
          <Box
            sx={{
              px: 2,
              py: 1.5,
              textAlign: "center",
              display: "flex",
              flexDirection: "column",
              gap: 1,
              alignItems: "center",
            }}
          >
            <Typography variant="caption" color="error">
              Unable to refresh history.
            </Typography>
            <Button
              data-cy="retry-refresh-chat-history"
              size="small"
              variant="outlined"
              onClick={() => void onRetryRefresh()}
              disabled={isRefreshing}
            >
              Retry
            </Button>
          </Box>
        )}

        {open &&
          hasLoadedOnce &&
          hasMore &&
          !needsReconcile &&
          !isLoading &&
          !isRefreshing &&
          !hasInitialLoadFailed &&
          !hasRefreshFailed && (
            <Box sx={{ px: 2, py: 1, textAlign: "center" }}>
              <Button
                data-cy="load-more-chat-history"
                size="small"
                variant="text"
                onClick={() => void onLoadNextPage()}
              >
                Load more
              </Button>
            </Box>
          )}

        {(isLoading || isRefreshing) && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
            <CircularProgress size={20} color="inherit" />
          </Box>
        )}
      </List>

      <ErrorBanner message={errorMessage} handleCloseError={onClearError} />
    </Box>
  );
}
