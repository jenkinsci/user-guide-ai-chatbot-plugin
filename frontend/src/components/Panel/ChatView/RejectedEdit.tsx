import { useState } from "react";
import { Alert, Box, Button, IconButton } from "@mui/material";
import CloseIcon from "@mui/icons-material/Close";
import { copyText } from "./ChatContent/Message/copyText";

export default function RejectedEdit({
  text,
  onDismiss,
}: {
  text: string;
  onDismiss: () => void;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    if (await copyText(text)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };

  return (
    <Alert
      severity="warning"
      sx={{ mx: 2, mb: 1, "& .MuiAlert-message": { flex: 1, minWidth: 0 } }}
      action={
        <>
          <Button color="inherit" size="small" onClick={handleCopy}>
            {copied ? "Copied!" : "Copy"}
          </Button>
          <IconButton
            aria-label="Dismiss edit"
            color="inherit"
            size="small"
            onClick={onDismiss}
          >
            <CloseIcon fontSize="small" />
          </IconButton>
        </>
      }
    >
      Your edit was not sent:
      <Box
        sx={{
          maxHeight: 120,
          overflowY: "auto",
          whiteSpace: "pre-wrap",
          overflowWrap: "anywhere",
        }}
      >
        {text}
      </Box>
    </Alert>
  );
}
