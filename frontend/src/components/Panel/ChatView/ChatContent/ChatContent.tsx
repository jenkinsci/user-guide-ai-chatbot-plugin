import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { Stack, Box, CircularProgress } from "@mui/material";
import type { QAPairEntity, QuestionEntity } from "../../../../models/models";
import Message from "./Message/Message";
import { customScrollbar } from "../../../../theme/scrollBarStyles";
import TypingIndicator from "./TypingIndicator";
import DateBadge from "./DateBadge";

const formatGroupDate = (dateString: string | Date) => {
  const d = new Date(dateString);
  return d.toLocaleDateString([], {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
};

// Skips turns that did not change, so typing stays fast in a long chat
const QAPair = memo(function QAPair({
  qaPair,
  editText,
  onEditTextChange,
  onEditConfirm,
  onRetry,
  actionsDisabled,
}: {
  qaPair: QAPairEntity;
  editText?: string;
  onEditTextChange: (qaPairId: number, text: string | null) => void;
  onEditConfirm: (m: QuestionEntity, newText: string) => void;
  onRetry: (m: QuestionEntity) => void;
  actionsDisabled: boolean;
}) {
  return (
    <Box
      className="qa-pair-group"
      data-date={formatGroupDate(qaPair.createdAt)}
      sx={{ display: "flex", flexDirection: "column", gap: 2 }}
    >
      {qaPair.question && (
        <Message
          key={`question-${qaPair.id}`}
          message={qaPair.question}
          onEditConfirm={onEditConfirm}
          editText={editText}
          onEditTextChange={(text) => onEditTextChange(qaPair.id, text)}
          actionsDisabled={actionsDisabled}
        />
      )}
      {qaPair.answer && qaPair.answer.content.length > 0 && (
        <Message
          key={`answer-${qaPair.answer.id}`}
          message={qaPair.answer}
          onRetry={() => onRetry(qaPair.question!)}
          actionsDisabled={actionsDisabled}
        />
      )}
    </Box>
  );
});

export default function ChatContent({
  messages,
  isBotReasoning,
  actionsDisabled,
  onEditMessage,
  onRetryMessage,
  edits,
  onEditTextChange,
  onLoadOlder,
  isLoadingOlder = false,
  hasMoreOlder = false,
}: {
  messages: QAPairEntity[];
  isBotReasoning: boolean;
  actionsDisabled: boolean;
  onEditMessage: (m: QuestionEntity, newText: string) => void;
  onRetryMessage: (m: QuestionEntity) => void;
  edits: Record<number, string>;
  onEditTextChange: (qaPairId: number, text: string | null) => void;
  onLoadOlder: () => void;
  isLoadingOlder?: boolean;
  hasMoreOlder?: boolean;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const distanceFromBottomRef = useRef<number | null>(null);

  const wasEmptyRef = useRef(true);

  const [visibleDate, setVisibleDate] = useState<string | null>(null);
  const [isDateBadgeVisible, setIsDateBadgeVisible] = useState(false);
  const scrollTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const editVisibleDate = async () => {
      setVisibleDate(formatGroupDate(messages[0].createdAt));
    };

    if (!visibleDate && messages.length > 0) {
      editVisibleDate();
    }
  }, [messages, visibleDate]);

  const handleScroll = () => {
    const container = containerRef.current;
    if (!container) return;

    if (container.scrollTop <= 5 && hasMoreOlder && !isLoadingOlder) {
      distanceFromBottomRef.current =
        container.scrollHeight - container.scrollTop;
      onLoadOlder();
    }

    const messageGroups = container.querySelectorAll(".qa-pair-group");
    let topVisibleGroup: Element | null = null;

    for (let i = 0; i < messageGroups.length; i++) {
      const el = messageGroups[i] as HTMLElement;
      if (el.offsetTop - container.offsetTop <= container.scrollTop + 80) {
        topVisibleGroup = el;
      } else {
        break;
      }
    }

    if (topVisibleGroup) {
      const currentGroupDate = topVisibleGroup.getAttribute("data-date");
      if (currentGroupDate && currentGroupDate !== visibleDate) {
        setVisibleDate(currentGroupDate);
      }
    }

    setIsDateBadgeVisible(true);
    if (scrollTimeoutRef.current) {
      clearTimeout(scrollTimeoutRef.current);
    }

    scrollTimeoutRef.current = setTimeout(() => {
      setIsDateBadgeVisible(false);
    }, 1500);
  };

  useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container || distanceFromBottomRef.current === null) return;

    container.scrollTop =
      container.scrollHeight - distanceFromBottomRef.current;

    if (!isLoadingOlder) {
      distanceFromBottomRef.current = null;
    }
  }, [messages, isLoadingOlder]);

  // Loading older turns leaves the newest one as it is, so it does not scroll
  const newestMessage = messages[messages.length - 1];

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    if (!newestMessage) {
      wasEmptyRef.current = true;
      return;
    }

    if (wasEmptyRef.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: "auto" });
      wasEmptyRef.current = false;
      return;
    }

    const isNearBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight <
      250;

    if (isBotReasoning || isNearBottom) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [newestMessage, isBotReasoning]);

  useEffect(() => {
    return () => {
      if (scrollTimeoutRef.current) clearTimeout(scrollTimeoutRef.current);
    };
  }, []);

  // Both change on every render, which would redraw every turn
  const handlersRef = useRef({ onEditMessage, onRetryMessage });
  useLayoutEffect(() => {
    handlersRef.current = { onEditMessage, onRetryMessage };
  });

  const onEditConfirm = useCallback(
    (message: QuestionEntity, newText: string) =>
      handlersRef.current.onEditMessage(message, newText),
    [],
  );

  const onRetry = useCallback(
    (message: QuestionEntity) => handlersRef.current.onRetryMessage(message),
    [],
  );

  return (
    <Box
      sx={{
        flex: 1,
        position: "relative",
        display: "flex",
        overflow: "hidden",
      }}
    >
      <DateBadge
        isDateBadgeVisible={isDateBadgeVisible}
        visibleDate={visibleDate}
      />
      <Stack
        ref={containerRef}
        onScroll={handleScroll}
        spacing={2}
        sx={(theme) => ({
          flex: 1,
          overflowY: "auto",
          scrollbarGutter: "stable",
          p: 2,
          overflowAnchor: "none",
          transition: theme.transitions.create("background-color"),
          ...customScrollbar(theme),
        })}
      >
        {isLoadingOlder && (
          <Box sx={{ display: "flex", justifyContent: "center", p: 1 }}>
            <CircularProgress size={24} />
          </Box>
        )}

        {messages.length === 0 && !isLoadingOlder && !isBotReasoning ? (
          <div>No messages</div>
        ) : (
          messages.map((m) => (
            <QAPair
              key={`qa-pair-${m.id}`}
              qaPair={m}
              editText={edits[m.id]}
              onEditTextChange={onEditTextChange}
              onEditConfirm={onEditConfirm}
              onRetry={onRetry}
              actionsDisabled={actionsDisabled}
            />
          ))
        )}

        {isBotReasoning && <TypingIndicator />}

        <div ref={messagesEndRef} />
      </Stack>
    </Box>
  );
}
