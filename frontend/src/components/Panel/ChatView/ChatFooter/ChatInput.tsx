import { Box, TextField, IconButton } from "@mui/material";
import SendIcon from "@mui/icons-material/Send";
import StopIcon from "@mui/icons-material/Stop";
import React from "react";

export default function ChatInput({
  handleSendMessage,
  isAnswering,
  canStop,
  handleStopAnswer,
  inputValue,
  setInputValue,
}: {
  handleSendMessage: (prompt: string) => void;
  isAnswering: boolean;
  canStop: boolean;
  handleStopAnswer: () => void;
  inputValue: string;
  setInputValue: (s: string) => void;
}) {
  const onSubmitHandler = (event: React.SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (inputValue.trim() && !isAnswering) {
      handleSendMessage(inputValue);
    }
  };

  return (
    <Box
      component="form"
      onSubmit={onSubmitHandler}
      sx={{
        p: 2,
        bgcolor: "background.paper",
        transition: (theme) => theme.transitions.create("background-color"),
      }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center" }}>
        <TextField
          title="Chat Input"
          slotProps={{
            htmlInput: {
              "data-cy": "chat-input",
            },
          }}
          fullWidth
          size="small"
          value={inputValue}
          onChange={(event) => setInputValue(event.target.value)}
          placeholder="Write your message..."
          sx={{
            "& .MuiOutlinedInput-root": {
              borderRadius: 3,
              bgcolor: (theme) =>
                theme.palette.mode === "light" ? "grey.50" : "grey.900",
            },
          }}
        />
        <IconButton
          title={isAnswering ? "Stop answer" : "Send message"}
          data-cy={isAnswering ? "stop-answer" : "send-message"}
          type={isAnswering ? "button" : "submit"}
          onClick={
            isAnswering
              ? (event) => {
                  // Stop can turn this back into the Send button before the
                  // click finishes, and the click must not submit the form
                  event.preventDefault();
                  handleStopAnswer();
                }
              : undefined
          }
          disabled={isAnswering && !canStop}
          color="primary"
          sx={{
            bgcolor: "primary.main",
            color: "primary.contrastText",
            borderRadius: 3,
            p: 1.3,
            "&:hover": {
              bgcolor: "primary.dark",
            },
          }}
        >
          {isAnswering ? (
            <StopIcon fontSize="small" />
          ) : (
            <SendIcon fontSize="small" />
          )}
        </IconButton>
      </Box>
    </Box>
  );
}
