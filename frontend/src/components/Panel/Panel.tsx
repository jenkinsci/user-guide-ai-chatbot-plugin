import { useState } from "react";
import { Box, Drawer } from "@mui/material";
import Header from "./Header/Header";
import type { ChatEntity } from "../../models/models";
import ChatList from "./ChatList/ChatList";
import ChatView from "./ChatView/ChatView";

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

  const onCreateChat = (chat: ChatEntity) => {
    setChats((prev) => [chat, ...prev]);
    setActiveChatId(chat.id);
  };

  const handleNewChat = () => {
    setActiveChatId(null);
    setIsListOpen(false);
  };

  const handleSelectChat = (chat: ChatEntity) => {
    setActiveChatId(chat.id);
    setIsListOpen(false);
  };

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
        <Box inert={isListOpen} sx={{ display: "contents" }}>
          <ChatView activeChatId={activeChatId} onCreateChat={onCreateChat} />
        </Box>
        <ChatList
          chats={chats}
          setChats={setChats}
          open={isListOpen}
          activeChatId={activeChatId}
          onSelectChat={handleSelectChat}
          onNewChat={handleNewChat}
          onChatDeleted={handleChatDeleted}
        />
      </Box>
    </Drawer>
  );
}
