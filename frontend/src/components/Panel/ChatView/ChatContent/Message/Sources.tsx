import { Box, Link, Typography } from "@mui/material";
import type { AnswerSource } from "../../../../../models/models";

const KIND_LABELS: Record<string, string> = {
  docs: "Docs",
  plugin: "Plugin",
  forum: "Forum",
  reddit: "Reddit",
};

function isSafeHttpUrl(url: unknown): url is string {
  if (typeof url !== "string") return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export default function Sources({ sources }: { sources?: AnswerSource[] | null }) {
  const validSources = Array.isArray(sources)
    ? sources.filter(
        (item): item is AnswerSource =>
          Boolean(item) &&
          typeof item.title === "string" &&
          item.title.length > 0 &&
          isSafeHttpUrl(item.url),
      )
    : [];

  if (validSources.length === 0) return null;

  return (
    <Box
      sx={{ mt: 1.5, pt: 1, borderTop: 1, borderColor: "divider" }}
      data-cy="sources"
    >
      <Typography
        variant="caption"
        component="div"
        sx={{ color: "text.secondary", fontWeight: 600 }}
      >
        Pages read for this answer
      </Typography>
      <Box component="ul" sx={{ m: 0, pl: 2.5, fontSize: "0.8125rem" }}>
        {validSources.map(({ title, url, kind }, index) => {
          const label = kind ? KIND_LABELS[kind] : undefined;
          return (
            <li key={`${url}-${index}`}>
              <Link
                href={url}
                color="inherit"
                target="_blank"
                rel="noopener noreferrer"
              >
                {title}
              </Link>
              {label && (
                <Typography
                  component="span"
                  variant="caption"
                  sx={{ color: "text.secondary", ml: 0.5 }}
                >
                  ({label})
                </Typography>
              )}
            </li>
          );
        })}
      </Box>
    </Box>
  );
}
