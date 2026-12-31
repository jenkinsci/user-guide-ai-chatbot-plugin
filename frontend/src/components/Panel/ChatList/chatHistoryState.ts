import { ChatEntity } from "../../../models/models";

export const CHAT_PAGE_LIMIT = 20;
export const CHAT_MAX_PAGE_LIMIT = 100;

export interface ChatApiItem {
  id: number;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatHistoryState {
  serverChats: ChatEntity[];
  localCreated: Map<number, ChatEntity>;
  optimisticRenames: Map<number, ChatEntity>;
  pendingDeletes: Set<number>;
  deletedIds: Set<number>;
  pendingRowOps: Set<number>;
  serverOffset: number;
  hasMore: boolean;
  hasLoadedOnce: boolean;
  isLoading: boolean;
  isRefreshing: boolean;
  needsReconcile: boolean;
  hasInitialLoadFailed: boolean;
  hasRefreshFailed: boolean;
  errorMessage: string | null;
}

export function initialChatHistoryState(): ChatHistoryState {
  return {
    serverChats: [],
    localCreated: new Map(),
    optimisticRenames: new Map(),
    pendingDeletes: new Set(),
    deletedIds: new Set(),
    pendingRowOps: new Set(),
    serverOffset: 0,
    hasMore: true,
    hasLoadedOnce: false,
    isLoading: false,
    isRefreshing: false,
    needsReconcile: false,
    hasInitialLoadFailed: false,
    hasRefreshFailed: false,
    errorMessage: null,
  };
}

export function compareChats(a: ChatEntity, b: ChatEntity): number {
  const timeDiff = b.updatedAt.getTime() - a.updatedAt.getTime();
  if (timeDiff !== 0) return timeDiff;
  return b.id - a.id;
}

export function mergeUniqueById(
  existing: ChatEntity[],
  incoming: ChatEntity[],
): ChatEntity[] {
  const byId = new Map<number, ChatEntity>();
  for (const chat of existing) {
    byId.set(chat.id, chat);
  }
  for (const chat of incoming) {
    byId.set(chat.id, chat);
  }
  return Array.from(byId.values());
}

export function selectDisplayedChats(state: ChatHistoryState): ChatEntity[] {
  const byId = new Map<number, ChatEntity>();

  for (const chat of state.serverChats) {
    byId.set(chat.id, chat);
  }
  for (const [id, chat] of state.localCreated) {
    byId.set(id, chat);
  }
  for (const [id, chat] of state.optimisticRenames) {
    byId.set(id, chat);
  }
  for (const id of state.pendingDeletes) {
    byId.delete(id);
  }
  for (const id of state.deletedIds) {
    byId.delete(id);
  }

  return Array.from(byId.values()).sort(compareChats);
}

export function planPrefixRequests(
  targetCount: number,
): Array<{ offset: number; limit: number }> {
  const total = Math.max(CHAT_PAGE_LIMIT, targetCount);
  const requests: Array<{ offset: number; limit: number }> = [];
  let offset = 0;

  while (offset < total) {
    const remaining = total - offset;
    const limit = Math.min(CHAT_MAX_PAGE_LIMIT, remaining);
    requests.push({ offset, limit });
    offset += limit;
  }

  return requests;
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === "AbortError") ||
    (error instanceof Error && error.name === "AbortError")
  );
}

export function isChatApiItem(value: unknown): value is ChatApiItem {
  if (!value || typeof value !== "object") return false;
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.id === "number" &&
    typeof candidate.user_id === "string" &&
    typeof candidate.title === "string" &&
    typeof candidate.created_at === "string" &&
    typeof candidate.updated_at === "string"
  );
}
