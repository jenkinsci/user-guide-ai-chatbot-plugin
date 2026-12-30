import { useRef, useState } from "react";
import { Box, Drawer } from "@mui/material";
import Header from "./Header/Header";
import type { ChatEntity } from "../../models/models";
import ChatList from "./ChatList/ChatList";
import ChatView from "./ChatView/ChatView";
import ErrorBanner from "../ErrorBanner";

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
  const [chats, setChats] = useState<ChatEntity[]>([]);
  const [isListOpen, setIsListOpen] = useState(false);
  // Changes only when the user opens another chat, so the chat view starts fresh
  // for it. A chat created by sending the first message keeps the same view.
  const [chatViewKey, setChatViewKey] = useState(0);
  const chatViewKeyRef = useRef(0);
  // Kept here because opening another chat replaces the chat view
  const [draft, setDraft] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const openChat = (chatId: number | null) => {
    // New Chat also starts a fresh view while the first chat is being created.
    if (chatId === null || chatId !== activeChatId) {
      setActiveChatId(chatId);
      chatViewKeyRef.current += 1;
      setChatViewKey(chatViewKeyRef.current);
    }
    setIsListOpen(false);
  };

  const onCreateChat = (chat: ChatEntity, viewKey: number) => {
    setChats((prev) => [chat, ...prev]);
    // The user may have opened another chat, or a new one, while this one was
    // being created, so only the view that created it opens it
    if (viewKey === chatViewKeyRef.current) {
      setActiveChatId((active) => (active === null ? chat.id : active));
    }
  };

  const handleNewChat = () => openChat(null);

  const handleSelectChat = (chat: ChatEntity) => openChat(chat.id);

  const handleChatDeleted = (chatId: number) => {
    setActiveChatId((currentId) => (currentId === chatId ? null : currentId));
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
        <ChatView
          key={chatViewKey}
          activeChatId={activeChatId}
          onCreateChat={(chat) => onCreateChat(chat, chatViewKey)}
          inputValue={draft}
          setInputValue={setDraft}
          onSendFailedAfterLeaving={() =>
            setErrorMessage("A message in another chat failed to send.")
          }
        />
        <ChatList
          chats={chats}
          setChats={setChats}
          open={isListOpen}
          activeChatId={activeChatId}
          onSelectChat={handleSelectChat}
          onNewChat={handleNewChat}
          onChatDeleted={handleChatDeleted}
        />
        <ErrorBanner
          message={errorMessage}
          handleCloseError={() => setErrorMessage(null)}
        />
      </Box>
    </Drawer>
  );
}
