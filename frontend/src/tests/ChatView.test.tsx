// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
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
let stopError: ApiError | undefined;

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
  stopError = undefined;
  isAnswering = false;
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    if (path.startsWith("context/"))
      return Response.json({ last_upload_at: null });
    if (method === "POST" && path.startsWith("chats/1/stop")) {
      if (stopError) throw stopError;
      return Response.json({ stopped: true });
    }
    if (path.startsWith("messages/")) throw new ApiError(404);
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

// Holds the draft like Panel does
function TestChatView({ activeChatId }: { activeChatId: number | null }) {
  const [draft, setDraft] = useState("");
  return (
    <ChatView
      activeChatId={activeChatId}
      onCreateChat={vi.fn()}
      inputValue={draft}
      setInputValue={setDraft}
      onSendFailedAfterLeaving={vi.fn()}
    />
  );
}

async function openChat() {
  const view = render(<TestChatView activeChatId={1} />);
  await waitFor(() => expect(shownTurnIds()).toHaveLength(PAGE_SIZE));
  return view;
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

test.each(["poll", "stop", "answer_failed"])(
  "keeps the expanded history when a remote answer ends via %s",
  async (outcome) => {
    turnIds = range(1, 30);
    isAnswering = true;
    await openChat();
    await loadOlder(20);

    isAnswering = false;
    if (outcome === "answer_failed") stopError = new ApiError(500, outcome);
    if (outcome !== "poll") fireEvent.click(screen.getByTitle("Stop answer"));

    await waitFor(() => expect(screen.queryByTitle("Stop answer")).toBeNull(), {
      timeout: 4000,
    });
    expect(shownTurnIds()).toEqual(range(11, 30));
  },
);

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

const composer = () =>
  screen.getByPlaceholderText<HTMLTextAreaElement>("Write your message...");

// Another tab edited turn 7, which replaced turns 7 to 10 with turn 11
function replaceTurn7Elsewhere(reloadFails: boolean) {
  turnIds = [...range(1, 6), 11];
  failHistory = reloadFails;
}

test.each([false, true])(
  "an edit of a turn replaced in another tab keeps its text (chat reload fails: %s)",
  async (reloadFails) => {
    turnIds = range(1, 10);
    await openChat();
    fireEvent.change(composer(), { target: { value: "My draft" } });
    fireEvent.click(screen.getAllByTitle("Edit Button")[6]);
    fireEvent.change(screen.getByDisplayValue("Question 7."), {
      target: { value: "My edit" },
    });

    replaceTurn7Elsewhere(reloadFails);
    fireEvent.click(screen.getByTitle("Confirm Edit Button"));

    const dismiss = await screen.findByRole("button", { name: "Dismiss edit" });
    await waitFor(() =>
      expect(shownTurnIds()).toEqual(
        reloadFails ? range(1, 10) : [...range(1, 6), 11],
      ),
    );
    expect(screen.getByText("My edit")).toBeDefined();
    expect(composer().value).toBe("My draft");

    fireEvent.click(dismiss);
    expect(screen.queryByText("My edit")).toBeNull();
  },
);

test.each([false, true])(
  "deleting a chat clears rejected edits (edit still pending: %s)",
  async (pending) => {
    turnIds = range(1, 10);
    const view = await openChat();
    fireEvent.click(screen.getAllByTitle("Edit Button")[6]);
    fireEvent.change(screen.getByDisplayValue("Question 7."), {
      target: { value: "Rejected text" },
    });
    replaceTurn7Elsewhere(false);
    fireEvent.click(screen.getByTitle("Confirm Edit Button"));
    if (!pending) await screen.findByText("Rejected text");

    // Panel keeps this view mounted. Delete before or after the 404 arrives.
    view.rerender(<TestChatView activeChatId={null} />);
    await screen.findByTitle("Send message");
    expect(screen.queryByText("Rejected text")).toBeNull();
  },
);

test("a retry of a turn replaced in another tab leaves no text behind", async () => {
  turnIds = range(1, 10);
  await openChat();

  replaceTurn7Elsewhere(false);
  fireEvent.click(screen.getAllByTitle("Retry Button")[6]);

  await waitFor(() => expect(shownTurnIds()).toEqual([...range(1, 6), 11]));
  expect(screen.queryByRole("button", { name: "Dismiss edit" })).toBeNull();
});

test("a second rejected edit keeps the first one", async () => {
  turnIds = range(1, 10);
  await openChat();
  const confirmEdit = async (id: number, text: string) => {
    const editButton = screen.getAllByTitle("Edit Button")[id - 1];
    await waitFor(() => expect(editButton).toHaveProperty("disabled", false));
    fireEvent.click(editButton);
    fireEvent.change(screen.getByDisplayValue(`Question ${id}.`), {
      target: { value: text },
    });
    fireEvent.click(screen.getByTitle("Confirm Edit Button"));
  };

  replaceTurn7Elsewhere(false);
  await confirmEdit(7, "First edit");
  await waitFor(() => expect(shownTurnIds()).toEqual([...range(1, 6), 11]));

  // The other tab then edited turn 3
  turnIds = [1, 2, 12];
  await confirmEdit(3, "Second edit");
  await waitFor(() => expect(shownTurnIds()).toEqual([1, 2, 12]));

  expect(screen.getByText("First edit")).toBeDefined();
  expect(screen.getByText("Second edit")).toBeDefined();

  // The newest one is on top
  fireEvent.click(screen.getAllByRole("button", { name: "Dismiss edit" })[0]);
  expect(screen.queryByText("Second edit")).toBeNull();
  expect(screen.getByText("First edit")).toBeDefined();
});
