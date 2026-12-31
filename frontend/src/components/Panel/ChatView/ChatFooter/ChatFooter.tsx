import ChatInput from "./ChatInput";
import { ChatTools } from "./ChatTools";

export default function ChatFooter({
  activeChatId,
  uploadState,
  onSendMessage,
  onUploadContext,
  inputValue,
  setInputValue,
}: {
  activeChatId: number | null;
  uploadState?: "uploading" | Date;
  onSendMessage: (prompt: string) => void;
  onUploadContext: () => Promise<void>;
  inputValue: string;
  setInputValue: (s: string) => void;
}) {
  const rootElement = document.getElementById("jenkins-ai-chatbot-root");
  const currentPageName =
    rootElement?.getAttribute("data-current-screen") || "";

  return (
    <div>
      <ChatTools
        key={activeChatId ?? "new"}
        activeChatId={activeChatId}
        uploadState={uploadState}
        onUploadContext={onUploadContext}
        currentPageName={currentPageName}
      />
      <ChatInput
        handleSendMessage={onSendMessage}
        inputValue={inputValue}
        setInputValue={setInputValue}
      />
    </div>
  );
}
