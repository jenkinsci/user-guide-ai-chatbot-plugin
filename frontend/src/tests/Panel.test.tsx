// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { apiCall } from "../api/api";
import Panel from "../components/Panel/Panel";

vi.mock("../api/api");

afterEach(() => {
  cleanup();
  vi.mocked(apiCall).mockReset();
});

const savedChat = {
  id: 1,
  user_id: "user",
  title: "Saved chat",
  created_at: "2026-06-07T10:00:00Z",
  updated_at: "2026-06-07T10:00:00Z",
};

function mockApiResponses(entries: [string, Response | Promise<Response>][]) {
  const responses = new Map(entries);
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    const response = responses.get(`${method} ${path}`);
    if (!response) throw new Error(`Unexpected request: ${method} ${path}`);
    return response;
  });
}

function renderPanel() {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  render(
    <Panel
      isOpen
      toggleChat={vi.fn()}
      isDarkMode={false}
      onToggleDarkMode={vi.fn()}
    />,
  );
}

test("sends the next message to a new chat after deleting the active chat", async () => {
  const prompt = "Start a new conversation";
  const newChat = { ...savedChat, id: 2, title: prompt };
  mockApiResponses([
    ["GET chats?limit=20&offset=0", Response.json({ items: [savedChat] })],
    ["GET chats/1?limit=10&offset=0", Response.json({ items: [] })],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
    ["DELETE chats/1", new Response(null, { status: 204 })],
    ["POST chats", Response.json(newChat)],
    ["GET context/2/last-upload", Response.json({ last_upload_at: null })],
    ["POST messages/send", new Response('data: {"content":"New reply"}\n')],
  ]);
  renderPanel();

  const historyButton = screen.getByTitle("Open History Button");
  fireEvent.click(historyButton);
  fireEvent.click(await screen.findByText(savedChat.title));
  fireEvent.click(historyButton);

  const chatRow = within(
    screen.getByRole("button", { name: "Chat History Item" }),
  );
  fireEvent.click(chatRow.getByTestId("DeleteOutlinedIcon"));
  await act(async () => {
    fireEvent.click(chatRow.getByTestId("CheckOutlinedIcon"));
  });
  expect(apiCall).toHaveBeenCalledWith({ method: "DELETE", path: "chats/1" });

  fireEvent.click(historyButton);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: prompt } });
  fireEvent.click(screen.getByTitle("Send message"));

  await screen.findByText("New reply");
  expect(apiCall).toHaveBeenCalledWith({
    method: "POST",
    path: "chats",
    payload: { title: prompt },
  });
  expect(apiCall).toHaveBeenCalledWith({
    method: "POST",
    path: "messages/send",
    payload: { chat_id: newChat.id, content: prompt },
  });
});

test("keeps the newly selected chat open when deletion of the previous chat finishes", async () => {
  const chatA = { ...savedChat, title: "Chat A" };
  const chatB = { ...savedChat, id: 2, title: "Chat B" };
  const previousMessage = "Earlier message in chat B";
  const prompt = "Continue chat B";
  let resolveDelete!: (response: Response) => void;
  const deleteResponse = new Promise<Response>((resolve) => {
    resolveDelete = resolve;
  });

  const chatBHistory = Response.json({
    items: [
      {
        id: 1,
        chat_id: chatB.id,
        created_at: chatB.created_at,
        question: {
          id: 1,
          content: previousMessage,
          created_at: chatB.created_at,
        },
      },
    ],
  });
  mockApiResponses([
    ["GET chats?limit=20&offset=0", Response.json({ items: [chatA, chatB] })],
    ["GET chats/1?limit=10&offset=0", Response.json({ items: [] })],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
    ["DELETE chats/1", deleteResponse],
    ["GET chats/2?limit=10&offset=0", chatBHistory],
    ["GET context/2/last-upload", Response.json({ last_upload_at: null })],
    ["POST messages/send", new Response('data: {"content":"New reply"}\n')],
  ]);
  renderPanel();

  const historyButton = screen.getByTitle("Open History Button");
  fireEvent.click(historyButton);
  fireEvent.click(await screen.findByText(chatA.title));
  fireEvent.click(historyButton);

  const row = screen
    .getByText(chatA.title)
    .closest<HTMLElement>('[aria-label="Chat History Item"]');
  if (!row) throw new Error("Chat A is missing from history");
  const chatRow = within(row);
  fireEvent.click(chatRow.getByTestId("DeleteOutlinedIcon"));
  fireEvent.click(chatRow.getByTestId("CheckOutlinedIcon"));
  expect(apiCall).toHaveBeenCalledWith({ method: "DELETE", path: "chats/1" });

  fireEvent.click(screen.getByText(chatB.title));
  await screen.findByText(previousMessage);
  await act(async () => {
    resolveDelete(new Response(null, { status: 204 }));
  });

  expect(screen.queryByText(previousMessage)).not.toBeNull();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: prompt } });
  fireEvent.click(screen.getByTitle("Send message"));
  await screen.findByText("New reply");
  expect(apiCall).toHaveBeenCalledWith({
    method: "POST",
    path: "messages/send",
    payload: { chat_id: chatB.id, content: prompt },
  });
});

test("New Chat stays open when a previous chat finishes being created", async () => {
  let resolveCreate!: (response: Response) => void;
  const pendingChat = new Promise<Response>((resolve) => {
    resolveCreate = resolve;
  });
  mockApiResponses([
    ["GET chats?limit=20&offset=0", Response.json({ items: [] })],
    ["POST chats", pendingChat],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
    [
      "POST messages/send",
      new Response(
        'data: {"event":"chunk","content":"Old reply"}\n\ndata: {"event":"done"}\n\n',
      ),
    ],
  ]);
  renderPanel();
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "First prompt" },
  });
  fireEvent.click(screen.getByTitle("Send message"));
  expect(apiCall).toHaveBeenCalledWith({
    method: "POST",
    path: "chats",
    payload: { title: "First prompt" },
  });

  fireEvent.click(screen.getByTitle("Open History Button"));
  fireEvent.click(screen.getByTitle("Create Chat History Item"));
  await act(async () => {
    resolveCreate(Response.json(savedChat));
  });

  expect(screen.queryByText("First prompt")).toBeNull();
  expect(screen.queryByText("Old reply")).toBeNull();
  fireEvent.click(screen.getByTitle("Open History Button"));
  expect(await screen.findByText(savedChat.title)).toBeDefined();
});

const composer = () =>
  screen.getByPlaceholderText<HTMLInputElement>("Write your message...");

const turn = {
  id: 7,
  chat_id: savedChat.id,
  created_at: savedChat.created_at,
  question: { id: 7, content: "Question 7", created_at: savedChat.created_at },
  answer: { id: 7, content: "Answer 7", created_at: savedChat.created_at },
};

async function openSavedChat() {
  fireEvent.click(screen.getByTitle("Open History Button"));
  fireEvent.click(await screen.findByText(savedChat.title));
  await screen.findByText("Question 7");
}

async function startNewChat() {
  fireEvent.click(screen.getByTitle("Open History Button"));
  await act(async () => {
    fireEvent.click(screen.getByTitle("Create Chat History Item"));
  });
}

function mockSavedChat(entries: [string, Response | Promise<Response>][] = []) {
  mockApiResponses([
    ["GET chats?limit=20&offset=0", Response.json({ items: [savedChat] })],
    ["GET chats/1?limit=10&offset=0", Response.json({ items: [turn] })],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
    ...entries,
  ]);
}

test("the draft survives New Chat and opening another chat", async () => {
  mockSavedChat();
  renderPanel();
  fireEvent.change(composer(), { target: { value: "My draft" } });

  await startNewChat();
  expect(composer().value).toBe("My draft");

  await openSavedChat();
  expect(composer().value).toBe("My draft");
});

const sendMessage = (text: string) => {
  fireEvent.change(composer(), { target: { value: text } });
  fireEvent.click(screen.getByTitle("Send message"));
};

const editTurn = (text: string) => {
  fireEvent.click(screen.getByTitle("Edit Button"));
  fireEvent.change(screen.getByDisplayValue("Question 7"), {
    target: { value: text },
  });
  fireEvent.click(screen.getByTitle("Confirm Edit Button"));
};

test.each([
  {
    name: "send",
    request: "POST messages/send",
    start: () => sendMessage("Unsent text"),
    newDraft: "",
    expectedDraft: "Unsent text",
  },
  {
    name: "send with a newer draft",
    request: "POST messages/send",
    start: () => sendMessage("Unsent text"),
    newDraft: "Newer draft",
    expectedDraft: "Newer draft",
  },
  {
    name: "edit",
    request: "PUT messages/7/edit",
    start: () => editTurn("Unsent text"),
    newDraft: "",
    expectedDraft: "Unsent text",
  },
  {
    name: "retry",
    request: "POST messages/7/retry",
    start: () => fireEvent.click(screen.getByTitle("Retry Button")),
    newDraft: "",
    expectedDraft: "",
  },
])(
  "reports a failure after the user left the chat: $name",
  async ({ request, start, newDraft, expectedDraft }) => {
    let fail!: (error: Error) => void;
    const response = new Promise<Response>((_, reject) => {
      fail = reject;
    });
    mockSavedChat([[request, response]]);
    renderPanel();
    await openSavedChat();

    start();
    const [method, path] = request.split(" ");
    await waitFor(() =>
      expect(apiCall).toHaveBeenCalledWith(
        expect.objectContaining({ method, path }),
      ),
    );
    await startNewChat();
    if (newDraft) fireEvent.change(composer(), { target: { value: newDraft } });
    await act(async () => fail(new Error("HTTP Error: 502")));

    screen.getByText("A message in another chat failed to send.");
    expect(composer().value).toBe(expectedDraft);
  },
);

test("an answer that breaks off after the user left the chat is not reported", async () => {
  let breakOff!: (error: Error) => void;
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(
        new TextEncoder().encode(
          'data: {"event":"started","qa_pair_id":8}\n\n',
        ),
      );
      breakOff = (error) => controller.error(error);
    },
  });
  mockSavedChat([["POST messages/send", new Response(body)]]);
  renderPanel();
  await openSavedChat();
  await act(async () => sendMessage("Sent text"));

  await startNewChat();
  await act(async () => breakOff(new Error("connection lost")));

  expect(
    screen.queryByText("A message in another chat failed to send."),
  ).toBeNull();
  expect(composer().value).toBe("");
});

test("a message sent while Upload Context creates the chat goes to that chat", async () => {
  let nextChatId = 1;
  let finishCreating = () => {};
  const creating = new Promise<void>((resolve) => {
    finishCreating = resolve;
  });
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    if (method === "POST" && path === "chats") {
      const id = nextChatId++;
      await creating;
      return Response.json({ ...savedChat, id });
    }
    if (path === "messages/send")
      return new Response(
        'data: {"event":"started","qa_pair_id":7}\n' +
          'data: {"content":"The reply"}\n' +
          'data: {"event":"done"}\n',
      );
    return Response.json({ last_upload_at: null, items: [] });
  });
  renderPanel();

  fireEvent.click(screen.getByTitle("Upload Context"));
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "Why did it fail?" },
  });
  fireEvent.click(screen.getByTitle("Send message"));
  finishCreating();

  await screen.findByText("The reply");
  const requests = vi.mocked(apiCall).mock.calls.map(([request]) => request);
  expect(requests.filter(({ path }) => path === "chats")).toHaveLength(1);
  expect(requests).toContainEqual({
    method: "POST",
    path: "messages/send",
    payload: { chat_id: 1, content: "Why did it fail?" },
  });
});

test("a send that fails after its chat was deleted does not show that chat again", async () => {
  let failSend = () => {};
  const sending = new Promise<Response>((_, reject) => {
    failSend = () => reject(new TypeError("Failed to fetch"));
  });
  mockSavedChat([
    ["POST messages/send", sending],
    ["DELETE chats/1", new Response(null, { status: 204 })],
    ["POST chats", Response.json({ ...savedChat, id: 2, title: "New chat" })],
    ["GET context/2/last-upload", Response.json({ last_upload_at: null })],
    ["POST context/2", Response.json({})],
  ]);
  renderPanel();
  await openSavedChat();
  sendMessage("Pending message");

  fireEvent.click(screen.getByTitle("Open History Button"));
  const chatRow = within(
    screen.getByRole("button", { name: "Chat History Item" }),
  );
  fireEvent.click(chatRow.getByTestId("DeleteOutlinedIcon"));
  await act(async () => {
    fireEvent.click(chatRow.getByTestId("CheckOutlinedIcon"));
  });
  await act(async () => {
    fireEvent.click(screen.getByTitle("Upload Context"));
  });
  await act(async () => failSend());

  expect(screen.queryByText("Question 7")).toBeNull();
  expect(composer().value).toBe("");
});

test("a reload that finishes after New Chat leaves the new draft alone", async () => {
  let finishReload = () => {};
  const reloading = new Promise<void>((resolve) => {
    finishReload = resolve;
  });
  const savedTurn = {
    ...turn,
    id: 8,
    question: { ...turn.question, id: 8, content: "continue" },
  };
  let sent = false;
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    if (path === "messages/send") {
      sent = true;
      throw new TypeError("Failed to fetch");
    }
    if (method === "GET" && path.startsWith("chats/1?")) {
      if (!sent) return Response.json({ items: [turn] });
      await reloading;
      return Response.json({ items: [savedTurn, turn] });
    }
    return Response.json({ last_upload_at: null, items: [savedChat] });
  });
  renderPanel();
  await openSavedChat();
  sendMessage("continue");
  await screen.findByText(/^Failed to send/);

  await startNewChat();
  fireEvent.change(composer(), { target: { value: "" } });
  fireEvent.change(composer(), { target: { value: "continue" } });
  await act(async () => {
    finishReload();
    await new Promise((resolve) => setTimeout(resolve, 20));
  });

  expect(composer().value).toBe("continue");
});

// Opens a chat whose next send is saved as turn 8, presses Stop before the server
// has sent the turn id, and returns a way to break the connection
async function stopBeforeStarted({
  accepted = false,
  stopResponse = async () => Response.json({ stopped: true }),
} = {}) {
  const savedTurn = {
    ...turn,
    id: 8,
    question: { ...turn.question, id: 8, content: "Sent text" },
  };
  let sent = false;
  let breakOff!: (error: Error) => void;
  const body = new ReadableStream({
    start(controller) {
      breakOff = (error) => controller.error(error);
    },
  });
  const response = accepted
    ? Promise.resolve(new Response(body))
    : new Promise<Response>((_, reject) => {
        breakOff = reject;
      });
  vi.mocked(apiCall).mockImplementation(async ({ method, path }) => {
    if (path === "messages/send") {
      sent = true;
      return response;
    }
    if (path.startsWith("chats/1/stop")) return stopResponse();
    if (method === "GET" && path.startsWith("chats/1?")) {
      return Response.json({
        items: sent ? [savedTurn, turn] : [turn],
        is_answering: sent,
      });
    }
    return Response.json({ last_upload_at: null, items: [savedChat] });
  });
  renderPanel();
  await openSavedChat();
  sendMessage("Sent text");
  const stop = screen.getByTitle<HTMLButtonElement>("Stop answer");
  await waitFor(() => expect(stop.disabled).toBe(false));
  await act(async () => {
    fireEvent.click(stop);
  });
  return () => act(async () => breakOff(new TypeError("Failed to fetch")));
}

const stopRequests = () =>
  vi
    .mocked(apiCall)
    .mock.calls.map(([{ path }]) => path)
    .filter((path) => path.includes("/stop"));

test.each([false, true])(
  "a stop is still sent when the connection breaks after the user left the chat (response started: %s)",
  async (accepted) => {
    const breakOff = await stopBeforeStarted({ accepted });
    await startNewChat();

    await breakOff();

    await waitFor(() =>
      expect(stopRequests()).toEqual(["chats/1/stop?qa_pair_id=8"]),
    );
    expect(screen.queryByText(/another chat/)).toBeNull();
    expect(composer().value).toBe("");
  },
);

test("a stop that fails after the user left the chat is reported", async () => {
  const breakOff = await stopBeforeStarted({
    stopResponse: async () => {
      throw new Error("HTTP Error: 502");
    },
  });
  await startNewChat();

  await breakOff();

  await screen.findByText("Failed to stop the answer in another chat.");
  expect(composer().value).toBe("");
});

test("a stop is still sent when the user leaves while the chat reloads", async () => {
  const breakOff = await stopBeforeStarted();
  const answer = vi.mocked(apiCall).getMockImplementation()!;
  let finishReload = () => {};
  const reloading = new Promise<void>((resolve) => {
    finishReload = resolve;
  });
  vi.mocked(apiCall).mockImplementation(async (request) => {
    if (request.path.startsWith("chats/1?")) await reloading;
    return answer(request);
  });
  await breakOff();
  await startNewChat();

  await act(async () => finishReload());

  await waitFor(() =>
    expect(stopRequests()).toEqual(["chats/1/stop?qa_pair_id=8"]),
  );
});
