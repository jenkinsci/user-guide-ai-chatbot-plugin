// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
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

test("moves a chat to the top of the history after a new message", async () => {
  const newerChat = {
    ...savedChat,
    id: 2,
    title: "Newer chat",
    updated_at: "2026-06-08T10:00:00Z",
  };
  mockApiResponses([
    [
      "GET chats?limit=20&offset=0",
      Response.json({ items: [newerChat, savedChat] }),
    ],
    ["GET chats/1?limit=10&offset=0", Response.json({ items: [] })],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
    ["POST messages/send", new Response('data: {"content":"New reply"}\n')],
  ]);
  renderPanel();

  const firstChat = () =>
    screen.getAllByRole("button", { name: "Chat History Item" })[0].textContent;

  fireEvent.click(screen.getByTitle("Open History Button"));
  await screen.findByText(savedChat.title);
  expect(firstChat()).toContain(newerChat.title);

  fireEvent.click(screen.getByText(savedChat.title));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Hello" } });
  fireEvent.click(screen.getByTitle("Send message"));
  await screen.findByText("New reply");

  expect(firstChat()).toContain(savedChat.title);
});
