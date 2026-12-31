import { useState, useCallback } from "react";
import { Box, Drawer } from "@mui/material";
import Header from "./Header/Header";
import type { ChatEntity } from "../../models/models";
import ChatList from "./ChatList/ChatList";
import ChatView from "./ChatView/ChatView";
import { useChatHistory } from "./ChatList/useChatHistory";

interface ChatPanelProps {
  isOpen: boolean;
  toggleChat: () => void;
  isDarkMode: boolean;
  onToggleDarkMode: () => void;
}

export default function Panel({
  isOpen,
  toggleChat,
  isDarkMode,
  onToggleDarkMode,
}: ChatPanelProps) {
  const [activeChatId, setActiveChatId] = useState<number | null>(null);
  const [isListOpen, setIsListOpen] = useState(false);

  const handleChatDeleted = useCallback((chatId: number) => {
    setActiveChatId((currentId) => (currentId === chatId ? null : currentId));
  }, []);

  const history = useChatHistory({ onChatDeleted: handleChatDeleted });

  const onCreateChat = useCallback(
    (chat: ChatEntity) => {
      history.handleChatCreated(chat);
      setActiveChatId(chat.id);
    },
    [history],
  );

  const handleNewChat = () => {
    setActiveChatId(null);
    setIsListOpen(false);
  };

  const handleSelectChat = (chat: ChatEntity) => {
    setActiveChatId(chat.id);
    setIsListOpen(false);
  };

  return (
    <Drawer
      anchor="right"
      open={isOpen}
      onClose={toggleChat}
      variant="persistent"
      sx={{
        "& .MuiDrawer-paper": {
          width: { xs: 350, sm: 450 },
          borderLeft: 1,
          borderColor: "divider",
          bgcolor: "background.paper",
          boxShadow: 24,
          transition: (theme) => theme.transitions.create("background-color"),
          display: "flex",
          flexDirection: "column",
        },
      }}
    >
      <Header
        isDarkMode={isDarkMode}
        toggleChat={toggleChat}
        onToggleDarkMode={onToggleDarkMode}
        toggleHistory={() => setIsListOpen((prev) => !prev)}
      />
      <Box
        sx={{
          position: "relative",
          flex: 1,
          display: "flex",
          flexDirection: "column",
          minHeight: 0,
        }}
      >
        <ChatView activeChatId={activeChatId} onCreateChat={onCreateChat} />
        <ChatList
          open={isListOpen}
          activeChatId={activeChatId}
          onSelectChat={handleSelectChat}
          onNewChat={handleNewChat}
          chats={history.chats}
          isLoading={history.isLoading}
          isRefreshing={history.isRefreshing}
          hasMore={history.hasMore}
          hasLoadedOnce={history.hasLoadedOnce}
          needsReconcile={history.needsReconcile}
          hasInitialLoadFailed={history.hasInitialLoadFailed}
          hasRefreshFailed={history.hasRefreshFailed}
          errorMessage={history.errorMessage}
          pendingRowOps={history.pendingRowOps}
          onLoadInitial={history.loadInitial}
          onLoadNextPage={history.loadNextPage}
          onRetryRefresh={history.retryRefresh}
          onDeleteChat={history.deleteChat}
          onEditChatTitle={history.renameChat}
          onClearError={history.clearError}
          registerBeforeCommitRefresh={history.registerBeforeCommitRefresh}
        />
      </Box>
    </Drawer>
  );
}
