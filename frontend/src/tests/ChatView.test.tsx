// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { apiCall, ApiError } from "../api/api";
import ChatView from "../components/Panel/ChatView/ChatView";

vi.mock("../api/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/api")>()),
  apiCall: vi.fn(),
}));

const CREATED_AT = "2026-06-07T10:00:00Z";
const PAGE_SIZE = 10;

let turnIds: number[];
let isAnswering: boolean;
let failHistory: boolean;
let stopError: ApiError;

const range = (first: number, last: number) =>
  Array.from({ length: last - first + 1 }, (_, i) => first + i);

function historyPage(path: string) {
  const query = new URLSearchParams(path.split("?")[1]);
  const beforeId = Number(query.get("before_id") ?? Infinity);
  const items = turnIds
    .filter((id) => id < beforeId)
    .sort((a, b) => b - a)
    .slice(Number(query.get("offset") ?? 0))
    .slice(0, Number(query.get("limit")))
    .map((id) => ({
      id,
      chat_id: 1,
      created_at: CREATED_AT,
      question: { id, content: `Question ${id}.`, created_at: CREATED_AT },
      answer: { id, content: `Answer ${id}.`, created_at: CREATED_AT },
    }));
  return Response.json({ items, is_answering: isAnswering });
}

beforeEach(() => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  failHistory = false;
  isAnswering = false;
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    if (path.startsWith("context/"))
      return Response.json({ last_upload_at: null });
    if (method === "POST" && path.startsWith("chats/1/stop")) throw stopError;
    if (method === "GET" && path.startsWith("chats/1?")) {
      if (failHistory) throw new ApiError(500);
      return historyPage(path);
    }
    throw new Error(`Unexpected request: ${method} ${path}`);
  });
});

afterEach(() => {
  cleanup();
  vi.mocked(apiCall).mockReset();
});

const shownTurnIds = () =>
  screen
    .queryAllByText(/^Question \d+\.$/)
    .map((element) => Number(element.textContent!.match(/\d+/)![0]));

async function openChat() {
  render(<ChatView activeChatId={1} onCreateChat={vi.fn()} />);
  await waitFor(() => expect(shownTurnIds()).toHaveLength(PAGE_SIZE));
}

async function loadOlder(expectedTurns: number) {
  const list = document.querySelector(".qa-pair-group")!.parentElement!;
  fireEvent.scroll(list);
  await waitFor(() => expect(shownTurnIds()).toHaveLength(expectedTurns));
}

test("load older skips no turns after another tab edited the chat", async () => {
  turnIds = range(1, 30);
  await openChat();

  // The other tab edited turn 26, which replaced turns 26 to 30 with turn 31
  turnIds = [...range(1, 25), 31];
  await loadOlder(20);
  await loadOlder(30);

  expect(shownTurnIds()).toEqual(range(1, 30));
});

test("a failed stop keeps the loaded turns", async () => {
  turnIds = range(1, 30);
  isAnswering = true;
  stopError = new ApiError(500);
  await openChat();
  await loadOlder(20);

  fireEvent.click(screen.getByTitle("Stop answer"));

  await screen.findByText("Failed to stop the answer. Please try again.");
  expect(shownTurnIds()).toEqual(range(11, 30));
});

test.each([false, true])(
  "a stop reports an answer that failed (chat reload fails: %s)",
  async (reloadFails) => {
    turnIds = range(1, 30);
    isAnswering = true;
    stopError = new ApiError(500, "answer_failed");
    await openChat();
    failHistory = reloadFails;
    isAnswering = false;
    const requestsBefore = vi.mocked(apiCall).mock.calls.length;

    fireEvent.click(screen.getByTitle("Stop answer"));

    // The stop request and the reload
    await waitFor(() =>
      expect(vi.mocked(apiCall).mock.calls.length).toBe(requestsBefore + 2),
    );
    await screen.findByText(
      "The answer ended with an error and may not have been saved.",
    );
    expect(
      screen.queryByText("Failed to load chat history. Please try again."),
    ).toBeNull();
  },
);
