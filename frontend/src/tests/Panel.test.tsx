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
      new Response('data: {"event":"chunk","content":"Old reply"}\n\ndata: {"event":"done"}\n\n'),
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
    if (newDraft)
      fireEvent.change(composer(), { target: { value: newDraft } });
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
        new TextEncoder().encode('data: {"event":"started","qa_pair_id":8}\n\n'),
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
