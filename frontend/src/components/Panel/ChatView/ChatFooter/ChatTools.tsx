import React, { useEffect, useState } from "react";
import {
  Box,
  Typography,
  Chip,
  CircularProgress,
  Tooltip,
} from "@mui/material";
import UploadFileIcon from "@mui/icons-material/UploadFile";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import SyncIcon from "@mui/icons-material/Sync";
import { apiCall } from "../../../../api/api";

interface ChatToolsProps {
  activeChatId: number | null;
  uploadState?: "uploading" | Date;
  currentPageName: string;
  onUploadContext: () => Promise<void>;
}

const formatDateToTwoDigit = (date: Date) => {
  const timeString = date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
  return timeString;
};

export function ChatTools({
  activeChatId,
  uploadState,
  currentPageName,
  onUploadContext,
}: ChatToolsProps) {
  const isUploading = uploadState === "uploading";
  const completedAt = uploadState instanceof Date ? uploadState : null;
  const [lookup, setLookup] = useState<{ completedAt: Date | null; time: string }>();
  const uploadedTime = lookup && lookup.completedAt === completedAt
    ? lookup.time
    : completedAt && formatDateToTwoDigit(completedAt);
  const [confirmationEndedAt, setConfirmationEndedAt] = useState(Date.now);
  const confirmationEndsAt = completedAt ? completedAt.getTime() + 2000 : 0;
  const showSuccessTick = confirmationEndsAt > confirmationEndedAt;

  useEffect(() => {
    if (!showSuccessTick) return;
    const timer = setTimeout(
      () => setConfirmationEndedAt(confirmationEndsAt),
      Math.max(0, confirmationEndsAt - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [confirmationEndsAt, showSuccessTick]);

  const isPersistentSavedState =
    !!uploadedTime && !isUploading && !showSuccessTick;

  useEffect(() => {
    let ignore = false;
    const fetchLastUploadDate = async () => {
      if (!activeChatId || isUploading) return;

      try {
        const response = await apiCall({
          method: "GET",
          path: `context/${activeChatId}/last-upload`,
        });
        const data = await response.json();

        const lastUploadAt = data["last_upload_at"];

        if (ignore || !lastUploadAt) return;

        setLookup({ completedAt, time: formatDateToTwoDigit(new Date(lastUploadAt)) });
      } catch (e) {
        console.log(e);
      }
    };

    fetchLastUploadDate();
    return () => {
      ignore = true;
    };
  }, [activeChatId, isUploading, completedAt]);

  return (
    <Box
      sx={{
        display: "flex",
        width: "100%",
        alignItems: "center",
        justifyContent: "space-between",
        borderTopLeftRadius: 3,
        borderTopRightRadius: 3,
        borderTop: 1,
        borderColor: "divider",
        bgcolor: "background.paper",
        px: 2,
        pt: 1,
        pb: 0.5,
        boxShadow: 1,
        transition: (theme) => theme.transitions.create("background-color"),
      }}
    >
      <Typography
        variant="body2"
        sx={{
          color: (theme) => `${theme.palette.text.secondary} !important`,
        }}
      >
        Page:{" "}
        <Typography
          component="span"
          variant="body2"
          sx={{
            fontWeight: 600,
            color: (theme) => `${theme.palette.text.primary} !important`,
          }}
        >
          {currentPageName}
        </Typography>
      </Typography>

      <Tooltip
        title={
          uploadedTime
            ? "Context saved. Click again to update with the latest page state."
            : "Upload current page context to chat"
        }
        placement="top"
        arrow
      >
        <Chip
          title="Upload Context"
          data-cy="upload-context"
          onClick={onUploadContext}
          disabled={isUploading}
          color={
            showSuccessTick || isPersistentSavedState ? "success" : "default"
          }
          variant={isPersistentSavedState ? "outlined" : "filled"}
          icon={
            isUploading ? (
              <CircularProgress size={16} color="inherit" />
            ) : showSuccessTick ? (
              <CheckCircleIcon fontSize="small" />
            ) : uploadedTime ? (
              <SyncIcon fontSize="small" />
            ) : (
              <UploadFileIcon fontSize="small" />
            )
          }
          label={
            isUploading
              ? "Uploading..."
              : showSuccessTick
                ? "Uploaded!"
                : uploadedTime
                  ? `Updated at ${uploadedTime}`
                  : "Upload Context"
          }
          sx={{
            fontWeight: 500,
            cursor: "pointer",
            "&:focus-visible": {
              outline: "2px solid",
              outlineColor: "primary.main",
              outlineOffset: "1px",
            },
            transition: "all 0.3s ease",
          }}
        />
      </Tooltip>
    </Box>
  );
}
