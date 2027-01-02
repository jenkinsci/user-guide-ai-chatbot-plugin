// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { apiCall } from "../api/api";
import Message from "../components/Panel/ChatView/ChatContent/Message/Message";
import ChatView from "../components/Panel/ChatView/ChatView";
import { AnswerEntity, type AnswerSource } from "../models/models";

vi.mock("../api/api");

afterEach(() => {
  cleanup();
  vi.mocked(apiCall).mockReset();
});

const agents: AnswerSource = {
  title: "Using agents",
  url: "https://www.jenkins.io/doc/book/using/using-agents/",
  kind: "docs",
};

function renderAnswer(sources?: AnswerSource[] | null) {
  const answer = new AnswerEntity({
    id: 1,
    content: "An answer.",
    created_at: "2026-06-07T10:00:00Z",
    sources,
  });
  render(<Message message={answer} onRetry={vi.fn()} />);
}

test("shows the page title, link, and kind label that opens in a new tab", () => {
  renderAnswer([agents]);

  const link = screen.getByRole("link", { name: "Using agents" });
  expect(screen.getByText("Pages read for this answer")).toBeTruthy();
  expect(screen.getByText("(Docs)")).toBeTruthy();
  expect(link.getAttribute("href")).toBe(agents.url);
  expect(link.getAttribute("target")).toBe("_blank");
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
});

test("ignores unsafe or malformed source entries without breaking the answer", () => {
  const mixed = [
    { title: "Bad", url: "javascript:alert(1)", kind: "docs" },
    { title: "Missing scheme", url: "www.jenkins.io", kind: "docs" },
    null,
    agents,
  ] as unknown as AnswerSource[];

  renderAnswer(mixed);

  expect(screen.getByText("An answer.")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Using agents" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Bad" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Missing scheme" })).toBeNull();
});

test("handles non-array sources safely without crashing the answer", () => {
  const answer = new AnswerEntity({
    id: 1,
    content: "Still visible.",
    created_at: "2026-06-07T10:00:00Z",
    sources: "invalid" as unknown as AnswerSource[],
  });
  render(<Message message={answer} onRetry={vi.fn()} />);

  expect(screen.getByText("Still visible.")).toBeTruthy();
  expect(screen.queryByText("Pages read for this answer")).toBeNull();
});

test.each([[[]], [null], [undefined]])(
  "shows no list when the sources are %s",
  (sources) => {
    renderAnswer(sources);

    expect(screen.queryByText("Pages read for this answer")).toBeNull();
  },
);

test("shows the sources of a streamed answer and of a loaded one", async () => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const git = { title: "git", url: "https://plugins.jenkins.io/git" };
  const message = { id: 1, created_at: "2026-06-07T10:00:00Z" };
  const saved = {
    ...message,
    chat_id: 1,
    question: { ...message, content: "Old question" },
    answer: { ...message, content: "Old answer", sources: [git] },
  };
  const stream = [
    { event: "chunk", content: "New answer" },
    { event: "sources", sources: [agents] },
    { event: "done" },
  ];
  vi.mocked(apiCall).mockImplementation(async ({ path }) => {
    if (path.startsWith("chats/1")) return Response.json({ items: [saved] });
    if (path === "messages/send")
      return new Response(
        stream.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
      );
    return Response.json({ last_upload_at: null });
  });
  render(<ChatView activeChatId={1} onCreateChat={vi.fn()} />);
  expect(await screen.findByRole("link", { name: "git" })).toBeTruthy();

  fireEvent.change(screen.getByRole("textbox"), { target: { value: "New?" } });
  fireEvent.click(screen.getByTitle("Send message"));

  expect(await screen.findByRole("link", { name: "Using agents" })).toBeTruthy();
  expect(screen.getByText("New answer")).toBeTruthy();
});
