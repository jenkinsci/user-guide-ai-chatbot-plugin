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

test("keeps covered conversation controls inert until Chat History closes", async () => {
  const question = {
    id: 1,
    content: "Build status?",
    created_at: savedChat.created_at,
  };
  const message = {
    id: 1,
    chat_id: savedChat.id,
    created_at: savedChat.created_at,
    question,
  };
  mockApiResponses([
    ["GET chats?limit=20&offset=0", Response.json({ items: [savedChat] })],
    ["GET chats/1?limit=10&offset=0", Response.json({ items: [message] })],
    ["GET context/1/last-upload", Response.json({ last_upload_at: null })],
  ]);
  renderPanel();

  const historyButton = screen.getByTitle("Open History Button");
  fireEvent.click(historyButton);
  fireEvent.click(await screen.findByText(savedChat.title));
  const editButton = await screen.findByTitle("Edit Button");
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "Unsent draft" } });

  fireEvent.click(historyButton);
  const newChat = screen.getByRole("button", { name: "New Chat" });
  expect(newChat.closest("[inert]")).toBeNull();
  expect(editButton.closest("[inert]")).not.toBeNull();
  expect(screen.getByTitle("Upload Context").closest("[inert]")).not.toBeNull();
  expect(input.closest("[inert]")).not.toBeNull();

  fireEvent.click(historyButton);
  expect(newChat.closest("[inert]")).not.toBeNull();
  expect(editButton.closest("[inert]")).toBeNull();
  expect(screen.getByRole("textbox")).toHaveProperty("value", "Unsent draft");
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
