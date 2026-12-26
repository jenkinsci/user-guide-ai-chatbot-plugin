import { Box, Typography } from "@mui/material";
import { AnswerEntity, QuestionEntity } from "../../../../../models/models";
import EditInput from "./EditInput";
import { useState } from "react";
import MessageActions from "./MessageActions";
import removeMd from "remove-markdown";
import CodeBlock from "./CodeBlock";
import { splitMessage } from "./splitMessage";
import { copyText } from "./copyText";

interface QuestionMessageProps {
  message: QuestionEntity;
  onEditConfirm: (message: QuestionEntity, newText: string) => void;
  // Opens the edit box with this text, from an edit of this question that failed
  failedEditText?: string;
  onRetry?: never;
}

interface AnswerMessageProps {
  message: AnswerEntity;
  onRetry: () => void;
  onEditConfirm?: never;
  failedEditText?: never;
}

export type MessageProps = (QuestionMessageProps | AnswerMessageProps) & {
  // Edit and retry wait until the current answer is finished or stopped
  actionsDisabled?: boolean;
};

function formatTime(date: Date) {
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function Message({
  message,
  onRetry,
  onEditConfirm,
  failedEditText,
  actionsDisabled = false,
}: MessageProps) {
  const isUser = message instanceof QuestionEntity;
  const [copied, setCopied] = useState(false);
  const [isEditing, setIsEditing] = useState(failedEditText !== undefined);
  const [editValue, setEditValue] = useState(failedEditText ?? message.content);

  const handleCopy = async () => {
    if (await copyText(message.content)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };

  const handleStartEdit = () => {
    setEditValue(message.content);
    setIsEditing(true);
  };

  const handleCancelEdit = () => {
    setEditValue(message.content);
    setIsEditing(false);
  };

  const handleConfirmEdit = () => {
    const trimmed = editValue.trim();
    // Keep the box open while an answer runs, so the edited text is not lost
    if (!trimmed || !onEditConfirm || actionsDisabled) return;
    onEditConfirm(message, trimmed);
    setIsEditing(false);
  };

  const cleanedResponse = message.content ? removeMd(message.content) : "";

  return (
    <Box
      className="message-row"
      sx={{
        display: "flex",
        flexDirection: "column",
        alignItems: isUser ? "flex-end" : "flex-start",
      }}
    >
      {isEditing ? (
        <EditInput
          editValue={editValue}
          handleCancelEdit={handleCancelEdit}
          handleConfirmEdit={handleConfirmEdit}
          confirmDisabled={actionsDisabled}
          setEditValue={setEditValue}
        />
      ) : (
        <Box
          sx={(theme) => ({
            maxWidth: "80%",
            minWidth: 0,
            px: 2,
            py: 1.25,
            fontSize: "0.875rem",
            boxShadow: theme.shadows[1],
            transition: theme.transitions.create(["background-color", "color"]),
            borderRadius: 2,
            wordBreak: "break-word",
            overflowWrap: "break-word",
            whiteSpace: "pre-wrap",
            ...(isUser
              ? {
                  bgcolor: "primary.main",
                  color: "primary.contrastText",
                  borderTopRightRadius: 0,
                }
              : {
                  bgcolor: "background.paper",
                  color: "text.primary",
                  border: `1px solid ${theme.palette.divider}`,
                  borderTopLeftRadius: 0,
                }),
          })}
        >
          {isUser
            ? cleanedResponse
            : splitMessage(message.content).map((piece, index) =>
                piece.kind === "code" ? (
                  <CodeBlock
                    key={index}
                    code={piece.content}
                    language={piece.language}
                  />
                ) : (
                  <Box key={index}>{removeMd(piece.content)}</Box>
                ),
              )}
        </Box>
      )}

      {!isEditing && (
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            gap: 0.5,
            mt: 0.5,
            px: 0.5,
            flexDirection: isUser ? "row-reverse" : "row",
          }}
        >
          <Typography
            variant="caption"
            sx={{ color: "text.disabled", fontWeight: 300, userSelect: "none" }}
          >
            {formatTime(message.createdAt)}
          </Typography>

          <MessageActions
            copied={copied}
            handleCopy={handleCopy}
            handleStartEdit={handleStartEdit}
            isUser={isUser}
            actionsDisabled={actionsDisabled}
            onRetry={() => onRetry!()}
          />
        </Box>
      )}
    </Box>
  );
}
