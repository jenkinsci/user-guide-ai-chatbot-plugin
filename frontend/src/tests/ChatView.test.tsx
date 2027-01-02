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
let questions: Record<number, string>;
let isAnswering: boolean;
let failHistory: boolean;
let stopError: ApiError | undefined;
let sendMessage: () => Promise<Response>;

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
      question: {
        id,
        content: questions[id] ?? `Question ${id}.`,
        created_at: CREATED_AT,
      },
      answer: { id, content: `Answer ${id}.`, created_at: CREATED_AT },
    }));
  return Response.json({ items, is_answering: isAnswering });
}

beforeEach(() => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  failHistory = false;
  stopError = undefined;
  questions = {};
  isAnswering = false;
  sendMessage = async () => {
    throw new ApiError(404);
  };
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    if (path.startsWith("context/"))
      return Response.json({ last_upload_at: null });
    if (method === "POST" && path.startsWith("chats/1/stop")) {
      if (stopError) throw stopError;
      return Response.json({ stopped: true });
    }
    if (path.startsWith("messages/")) return sendMessage();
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

const requestedPaths = () =>
  vi.mocked(apiCall).mock.calls.map(([{ path }]) => path);

// Holds the draft like Panel does
function TestChatView({ activeChatId }: { activeChatId: number | null }) {
  const [draft, setDraft] = useState("");
  return (
    <ChatView
      activeChatId={activeChatId}
      onCreateChat={vi.fn()}
      inputValue={draft}
      setInputValue={setDraft}
      onErrorAfterLeaving={vi.fn()}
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

test.each([false, true])(
  "a send whose response is lost shows what the server has (turn saved: %s)",
  async (saved) => {
    turnIds = range(1, 10);
    await openChat();
    sendMessage = async () => {
      if (saved) {
        turnIds = range(1, 11);
        isAnswering = true;
      }
      throw new TypeError("Failed to fetch");
    };

    fireEvent.change(composer(), { target: { value: "Question 11." } });
    fireEvent.click(screen.getByTitle("Send message"));

    await screen.findByText(
      saved ? /^Lost the connection/ : /^Failed to send the message/,
    );
    await screen.findByTitle(saved ? "Stop answer" : "Send message");
    await waitFor(() => expect(shownTurnIds()).toContain(saved ? 11 : 10));
    expect(shownTurnIds().filter((id) => id === 11)).toHaveLength(
      saved ? 1 : 0,
    );
    expect(requestedPaths().at(-1)).toMatch(/^chats\/1\?/);
    expect(composer().value).toBe(saved ? "" : "Question 11.");
  },
);

test("Stop works when the history loaded just before the first turn was saved", async () => {
  turnIds = [];
  isAnswering = true;
  render(<TestChatView activeChatId={1} />);
  const stop = await screen.findByTitle("Stop answer");

  turnIds = [1];
  fireEvent.click(stop);

  await waitFor(() =>
    expect(vi.mocked(apiCall)).toHaveBeenCalledWith({
      method: "POST",
      path: "chats/1/stop?qa_pair_id=1",
    }),
  );
});

test("loading older turns during a remote answer does not scroll to the bottom", async () => {
  turnIds = range(1, 30);
  isAnswering = true;
  await openChat();
  const list = document.querySelector(".qa-pair-group")!.parentElement!;
  Object.defineProperty(list, "scrollHeight", { value: 5000 });
  vi.mocked(HTMLElement.prototype.scrollIntoView).mockClear();

  await loadOlder(20);

  expect(HTMLElement.prototype.scrollIntoView).not.toHaveBeenCalled();
});

test("edit and retry stay disabled until every page of a reload has landed", async () => {
  turnIds = range(1, 120);
  isAnswering = true;
  await openChat();
  for (let turns = 20; turns <= 110; turns += 10) await loadOlder(turns);

  let releaseOlderPage = () => {};
  const olderPage = new Promise<void>((resolve) => {
    releaseOlderPage = resolve;
  });
  const answerRequest = vi.mocked(apiCall).getMockImplementation()!;
  vi.mocked(apiCall).mockImplementation(async (request) => {
    if (request.path.includes("before_id")) await olderPage;
    return answerRequest(request);
  });
  isAnswering = false;
  fireEvent.click(screen.getByTitle("Stop answer"));
  await screen.findByTitle("Send message");

  const buttons = ["Edit Button", "Retry Button"].map((title) =>
    screen.getAllByTitle<HTMLButtonElement>(title).at(-1)!,
  );
  expect(buttons.map((button) => button.disabled)).toEqual([true, true]);

  releaseOlderPage();
  await waitFor(() =>
    expect(buttons.map((button) => button.disabled)).toEqual([false, false]),
  );
  expect(shownTurnIds()).toEqual(range(11, 120));
}, 20_000);

test("an open edit of an old turn keeps its text through a reload of several pages", async () => {
  turnIds = range(1, 120);
  await openChat();
  for (let turns = 20; turns <= 110; turns += 10) await loadOlder(turns);
  fireEvent.click(screen.getAllByTitle("Edit Button")[0]);
  fireEvent.change(screen.getByDisplayValue("Question 11."), {
    target: { value: "My edit" },
  });

  let olderPages = 0;
  const answerRequest = vi.mocked(apiCall).getMockImplementation()!;
  vi.mocked(apiCall).mockImplementation(async (request) => {
    if (request.path.includes("before_id")) {
      olderPages += 1;
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    return answerRequest(request);
  });
  sendMessage = async () => {
    throw new ApiError(500);
  };
  fireEvent.change(composer(), { target: { value: "Hello" } });
  fireEvent.click(screen.getByTitle("Send message"));
  // Two pages with over 100 turns take a while to render here
  await screen.findByTitle("Send message", {}, { timeout: 5000 });

  expect(olderPages).toBe(1);
  expect(screen.getByDisplayValue("My edit")).toBeDefined();
}, 20_000);

test("an edit of a turn replaced in another tab keeps as many turns loaded", async () => {
  turnIds = range(1, 30);
  await openChat();
  await loadOlder(20);
  await loadOlder(30);

  // The other tab edited turn 5 and then sent more messages
  turnIds = [...range(1, 4), ...range(31, 60)];
  fireEvent.click(screen.getAllByTitle("Edit Button")[4]);
  fireEvent.change(screen.getByDisplayValue("Question 5."), {
    target: { value: "My edit" },
  });
  fireEvent.click(screen.getByTitle("Confirm Edit Button"));

  await screen.findByRole("button", { name: "Dismiss edit" });
  await screen.findByTitle("Send message");
  expect(shownTurnIds()).toEqual(range(31, 60));
});

test.each(["Edit", "Retry"])(
  "%s whose response is lost shows the turn the server saved",
  async (action) => {
    turnIds = range(1, 10);
    await openChat();
    questions[11] = action === "Edit" ? "My edit" : "Question 10.";
    sendMessage = async () => {
      turnIds = [...range(1, 9), 11];
      isAnswering = true;
      throw new TypeError("Failed to fetch");
    };

    fireEvent.click(screen.getAllByTitle(`${action} Button`).at(-1)!);
    if (action === "Edit") {
      fireEvent.change(screen.getByDisplayValue("Question 10."), {
        target: { value: "My edit" },
      });
      fireEvent.click(screen.getByTitle("Confirm Edit Button"));
    }

    await screen.findByText(/^Lost the connection/);
    await screen.findByTitle("Stop answer");
    expect(screen.getByText("Answer 11.")).toBeDefined();
  },
);

const send = (text: string) => {
  fireEvent.change(composer(), { target: { value: text } });
  fireEvent.click(screen.getByTitle("Send message"));
};

const openEdit = (turnId: number, text: string) => {
  fireEvent.click(
    screen.getAllByTitle("Edit Button")[shownTurnIds().indexOf(turnId)],
  );
  fireEvent.change(screen.getByDisplayValue(`Question ${turnId}.`), {
    target: { value: text },
  });
};

const confirmEdit = () =>
  fireEvent.click(screen.getByTitle("Confirm Edit Button"));

const loseResponse = (saveTurn: () => void) => async () => {
  saveTurn();
  throw new TypeError("Failed to fetch");
};

test("a saved send whose response is lost keeps the oldest turn and its open edit", async () => {
  turnIds = range(1, 10);
  await openChat();
  openEdit(1, "My edit");
  sendMessage = loseResponse(() => {
    turnIds = range(1, 11);
  });

  send("Question 11.");

  await screen.findByText(/^Lost the connection/);
  expect(screen.getByDisplayValue("My edit")).toBeDefined();
});

test("a failed edit whose turn is gone after the reload keeps its text", async () => {
  turnIds = range(1, 10);
  await openChat();
  openEdit(7, "My edit");
  sendMessage = loseResponse(() => {
    turnIds = [1, 2, 3, 11];
  });

  confirmEdit();

  const dismiss = await screen.findByRole("button", { name: "Dismiss edit" });
  expect(screen.getByText("My edit")).toBeDefined();
  fireEvent.click(dismiss);
  expect(screen.queryByText("My edit")).toBeNull();
});

test("a retry keeps the failed edit of an earlier turn open", async () => {
  turnIds = range(1, 10);
  await openChat();
  sendMessage = async () => {
    throw new ApiError(500);
  };
  openEdit(2, "My edit");
  confirmEdit();
  await screen.findByText(/^Failed to send/);
  await screen.findByTitle("Send message");
  fireEvent.change(screen.getByDisplayValue("My edit"), {
    target: { value: "My longer edit" },
  });

  fireEvent.click(screen.getAllByTitle("Retry Button").at(-1)!);
  await screen.findByTitle("Stop answer");
  await screen.findByTitle("Send message");

  expect(screen.getByDisplayValue("My longer edit")).toBeDefined();
});

test("the same question sent in another tab does not confirm a failed edit", async () => {
  turnIds = range(1, 10);
  await openChat();
  openEdit(4, "continue");
  questions[11] = "continue";
  sendMessage = loseResponse(() => {
    turnIds = range(1, 11);
  });

  confirmEdit();

  await screen.findByTitle("Send message");
  expect(screen.getByText(/^Failed to send/)).toBeDefined();
  expect(screen.getByDisplayValue("continue")).toBeDefined();
});

test("a stop pressed before the response is lost still stops the answer", async () => {
  turnIds = range(1, 10);
  await openChat();
  let failSend = () => {};
  sendMessage = () =>
    new Promise((_, reject) => {
      failSend = () => reject(new TypeError("Failed to fetch"));
    });
  send("Question 11.");
  const stop = screen.getByTitle<HTMLButtonElement>("Stop answer");
  await waitFor(() => expect(stop.disabled).toBe(false));
  fireEvent.click(stop);

  turnIds = range(1, 11);
  isAnswering = true;
  failSend();

  await waitFor(() =>
    expect(requestedPaths()).toContain("chats/1/stop?qa_pair_id=11"),
  );
});

test("a saved send is not reported as failed when only an older page fails to load", async () => {
  turnIds = range(1, 120);
  await openChat();
  for (let turns = 20; turns <= 110; turns += 10) await loadOlder(turns);
  const answerRequest = vi.mocked(apiCall).getMockImplementation()!;
  vi.mocked(apiCall).mockImplementation(async (request) => {
    if (request.path.includes("before_id")) throw new ApiError(500);
    return answerRequest(request);
  });
  sendMessage = loseResponse(() => {
    turnIds = range(1, 121);
  });

  send("Question 121.");

  await screen.findByText(/^Lost the connection/);
  await screen.findByTitle("Send message");
  expect(composer().value).toBe("");
}, 20_000);

test.each(["Edit", "Retry"])(
  "%s that fails keeps the open edits of later turns",
  async (action) => {
    turnIds = range(1, 10);
    await openChat();
    sendMessage = async () => {
      throw new ApiError(500);
    };
    openEdit(8, "Failed edit");
    confirmEdit();
    await screen.findByText(/^Failed to send/);
    await screen.findByTitle("Send message");
    fireEvent.change(screen.getByDisplayValue("Failed edit"), {
      target: { value: "Longer failed edit" },
    });
    // Turn 8 has an edit box in place of its text
    fireEvent.click(screen.getAllByTitle("Edit Button").at(-1)!);
    fireEvent.change(screen.getByDisplayValue("Question 10."), {
      target: { value: "Unsent edit" },
    });

    if (action === "Edit") {
      openEdit(5, "Another edit");
      fireEvent.click(screen.getAllByTitle("Confirm Edit Button")[0]);
    } else {
      fireEvent.click(screen.getAllByTitle("Retry Button")[4]);
    }
    await screen.findByTitle("Stop answer");
    await screen.findByTitle("Send message");

    expect(screen.getByDisplayValue("Longer failed edit")).toBeDefined();
    expect(screen.getByDisplayValue("Unsent edit")).toBeDefined();
    if (action === "Edit")
      expect(screen.getByDisplayValue("Another edit")).toBeDefined();
  },
);

test("an edit that was saved drops the open edits of the turns it removed", async () => {
  turnIds = range(1, 10);
  await openChat();
  openEdit(8, "Unsent edit");
  openEdit(5, "Question 11.");
  sendMessage = loseResponse(() => {
    turnIds = [...range(1, 4), 11];
  });

  fireEvent.click(screen.getAllByTitle("Confirm Edit Button")[0]);

  await screen.findByText(/^Lost the connection/);
  await screen.findByTitle("Send message");
  expect(shownTurnIds()).toEqual([...range(1, 4), 11]);
  expect(screen.queryByText("Unsent edit")).toBeNull();
  expect(screen.queryByDisplayValue("Unsent edit")).toBeNull();
});

test("an open edit keeps its text when another tab removes its turn", async () => {
  turnIds = range(1, 10);
  await openChat();
  openEdit(7, "My edit");

  // The chat reloads after the other tab replaced turns 4 to 10
  sendMessage = loseResponse(() => {
    turnIds = [1, 2, 3, 11, 12];
    questions[12] = "Next question";
  });
  send("Next question");

  await screen.findByText(/^Lost the connection/);
  expect(screen.getByText("My edit")).toBeDefined();
});
