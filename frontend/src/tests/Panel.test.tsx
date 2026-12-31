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
import ChatView from "../components/Panel/ChatView/ChatView";

vi.mock("../api/api");

afterEach(() => {
  cleanup();
  vi.useRealTimers();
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

function uploadLabelFor(timestamp: string | null) {
  if (!timestamp) return "Upload Context";
  const time = new Date(timestamp).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
  return "Updated at " + time;
}

test("ignores chat A's messages when its history arrives after switching to B", async () => {
  let finishHistory!: (response: Response) => void;
  const pendingHistory = new Promise<Response>((resolve) => {
    finishHistory = resolve;
  });
  mockApiResponses([
    ["GET chats/1?limit=10&offset=0", pendingHistory],
    ["GET chats/2?limit=10&offset=0", Response.json({ items: [] })],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
    ["GET context/2/last-upload", Response.json({ last_upload_at: null })],
  ]);
  const onCreateChat = vi.fn();
  const { rerender } = render(
    <ChatView activeChatId={1} onCreateChat={onCreateChat} />,
  );
  expect(apiCall).toHaveBeenCalledWith({
    method: "GET",
    path: "chats/1?limit=10&offset=0",
  });
  rerender(<ChatView activeChatId={2} onCreateChat={onCreateChat} />);
  await screen.findByText("No messages");

  await act(async () => {
    finishHistory(Response.json({
      items: [{
        id: 1,
        chat_id: 1,
        created_at: savedChat.created_at,
        question: {
          id: 1,
          content: "Only in chat A",
          created_at: savedChat.created_at,
        },
      }],
    }));
  });
  expect(screen.queryByText("Only in chat A")).toBeNull();
  expect(screen.getByText("No messages")).toBeTruthy();
});

test.each([
  { state: "Upload Context label", lastUpload: null },
  { state: "saved timestamp", lastUpload: "2026-06-07T11:45:00Z" },
])(
  "keeps chat B's $state when chat A's upload time arrives late",
  async ({ lastUpload }) => {
    const chatA = { ...savedChat, title: "Chat A" };
    const chatB = { ...savedChat, id: 2, title: "Chat B" };
    let resolveChatA!: (response: Response) => void;
    const pendingUploadTime = new Promise<Response>((resolve) => {
      resolveChatA = resolve;
    });
    mockApiResponses([
      ["GET chats?limit=20&offset=0", Response.json({ items: [chatA, chatB] })],
      ["GET chats/1?limit=10&offset=0", Response.json({ items: [] })],
      ["GET context/1/last-upload", pendingUploadTime],
      ["GET chats/2?limit=10&offset=0", Response.json({ items: [] })],
      ["GET context/2/last-upload", Response.json({ last_upload_at: lastUpload })],
    ]);
    renderPanel();

    const historyButton = screen.getByTitle("Open History Button");
    fireEvent.click(historyButton);
    fireEvent.click(await screen.findByText(chatA.title));
    expect(apiCall).toHaveBeenCalledWith({
      method: "GET",
      path: "context/1/last-upload",
    });

    fireEvent.click(historyButton);
    fireEvent.click(await screen.findByText(chatB.title));
    expect(apiCall).toHaveBeenCalledWith({
      method: "GET",
      path: "context/2/last-upload",
    });
    const expectedLabel = uploadLabelFor(lastUpload);
    await screen.findByText(expectedLabel);

    await act(async () => {
      resolveChatA(Response.json({ last_upload_at: "2026-06-07T09:15:00Z" }));
    });
    expect(screen.getByTitle("Upload Context").textContent).toBe(expectedLabel);
  },
);

test.each([
  { destination: "Chat B", savedTime: null },
  { destination: "Chat B", savedTime: "2026-06-07T11:45:00Z" },
  { destination: "New Chat", savedTime: null },
])(
  "keeps the upload button in $destination (saved time: $savedTime) when A uploads",
  async ({ destination, savedTime }) => {
    const chatB = { ...savedChat, id: 2, title: "Chat B" };
    let finishUpload!: (response: Response) => void;
    const upload = new Promise<Response>((resolve) => {
      finishUpload = resolve;
    });
    mockApiResponses([
      ["GET chats?limit=20&offset=0", Response.json({ items: [savedChat, chatB] })],
      ["GET chats/1?limit=10&offset=0", Response.json({ items: [] })],
      ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
      ["POST context/1", upload],
      ["GET chats/2?limit=10&offset=0", Response.json({ items: [] })],
      ["GET context/2/last-upload", Response.json({ last_upload_at: savedTime })],
    ]);
    renderPanel();
    const history = screen.getByTitle("Open History Button");
    fireEvent.click(history);
    fireEvent.click(await screen.findByText(savedChat.title));
    fireEvent.click(screen.getByTitle("Upload Context"));
    await screen.findByText("Uploading...");

    fireEvent.click(history);
    fireEvent.click(await screen.findByText(destination));
    const expectedLabel = uploadLabelFor(savedTime);
    await screen.findByText(expectedLabel);
    vi.useFakeTimers();
    await act(async () => {
      finishUpload(Response.json({ success: true }));
    });
    expect(screen.getByTitle("Upload Context").textContent).toBe(expectedLabel);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });
    expect(screen.getByTitle("Upload Context").textContent).toBe(expectedLabel);
  },
);

test("shows upload progress and success in the chat created by the upload", async () => {
  let finishUpload!: (response: Response) => void;
  const upload = new Promise<Response>((resolve) => {
    finishUpload = resolve;
  });
  mockApiResponses([
    ["GET chats?limit=20&offset=0", Response.json({ items: [] })],
    ["POST chats", Response.json(savedChat)],
    ["POST context/1", upload],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
  ]);
  renderPanel();
  fireEvent.click(screen.getByTitle("Upload Context"));
  await waitFor(() => expect(apiCall).toHaveBeenCalledWith({
    method: "POST",
    path: "context/1",
    payload: {},
  }));
  expect(screen.getByTitle("Upload Context").textContent).toBe("Uploading...");

  await act(async () => {
    finishUpload(Response.json({ success: true }));
  });
  await screen.findByText("Uploaded!");
});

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
