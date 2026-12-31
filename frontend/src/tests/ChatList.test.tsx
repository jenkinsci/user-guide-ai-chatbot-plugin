// @vitest-environment jsdom
import { describe, expect, test, vi, afterEach, beforeEach } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { useState } from "react";
import ChatList from "../components/Panel/ChatList/ChatList";
import { apiCall } from "../api/api";
import { ChatEntity } from "../models/models";

vi.mock("../api/api", () => ({ apiCall: vi.fn() }));

function rawChat(id: number, title: string, updatedAt: string) {
  return {
    id,
    user_id: "jenkins-chatbot",
    title,
    created_at: updatedAt,
    updated_at: updatedAt,
  };
}

function page(items: ReturnType<typeof rawChat>[]) {
  return { ok: true, json: async () => ({ items }) } as Response;
}

const onNewChat = vi.fn();
const onChatDeleted = vi.fn();

function ListWithState({ open = true }: { open?: boolean }) {
  const [chats, setChats] = useState<ChatEntity[]>([]);
  return (
    <ChatList
      open={open}
      activeChatId={2}
      onSelectChat={vi.fn()}
      onNewChat={onNewChat}
      onChatDeleted={onChatDeleted}
      chats={chats}
      setChats={setChats}
    />
  );
}

async function renderList(open = true) {
  await act(async () => {
    render(<ListWithState open={open} />);
  });
}

function titles() {
  return screen
    .getAllByLabelText("Chat History Item")
    .map((item) => item.textContent);
}

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.restoreAllMocks();
});

describe("ChatList", () => {
  describe("loading", () => {
    test("does not load anything while closed", async () => {
      await renderList(false);

      expect(apiCall).not.toHaveBeenCalled();
    });

    test("loads the first page and shows the newest chat first", async () => {
      vi.mocked(apiCall).mockResolvedValue(
        page([
          rawChat(1, "Old chat", "2026-06-06T11:30:00Z"),
          rawChat(2, "New chat", "2026-06-07T11:30:00Z"),
        ]),
      );

      await renderList();

      expect(apiCall).toHaveBeenCalledWith({
        method: "GET",
        path: "chats?limit=20&offset=0",
      });
      expect(titles()[0]).toContain("New chat");
      expect(titles()[1]).toContain("Old chat");
    });

    test("marks the active chat", async () => {
      vi.mocked(apiCall).mockResolvedValue(
        page([rawChat(2, "Active chat", new Date().toISOString())]),
      );

      await renderList();

      expect(
        screen
          .getByLabelText("Chat History Item")
          .classList.contains("Mui-selected"),
      ).toBe(true);
    });

    test("shows a spinner while loading", async () => {
      vi.mocked(apiCall).mockReturnValue(new Promise(() => {}));

      await renderList();

      expect(screen.getByRole("progressbar")).toBeDefined();
      expect(screen.queryByText("No saved conversations")).toBeNull();
    });

    test("shows a message when there are no chats", async () => {
      vi.mocked(apiCall).mockResolvedValue(page([]));

      await renderList();

      expect(screen.getByText("No saved conversations")).toBeDefined();
    });

    test("calls onNewChat from the New Chat button", async () => {
      vi.mocked(apiCall).mockResolvedValue(page([]));
      await renderList();

      fireEvent.click(screen.getByText("New Chat"));

      expect(onNewChat).toHaveBeenCalled();
    });
  });

  describe("load errors", () => {
    test("shows a retry button when the first load fails", async () => {
      vi.mocked(apiCall).mockRejectedValue(new Error("offline"));

      await renderList();

      expect(screen.getByText("Unable to load history.")).toBeDefined();
      expect(
        screen.getByText(
          "Failed to load chat history. Please try again later.",
        ),
      ).toBeDefined();
    });

    test("treats an HTTP error as a failed load", async () => {
      vi.mocked(apiCall).mockResolvedValue({
        ok: false,
        status: 500,
        json: async () => ({ items: [] }),
      } as Response);

      await renderList();

      expect(screen.getByText("Unable to load history.")).toBeDefined();
    });

    test("loads the chats again with Retry", async () => {
      vi.mocked(apiCall).mockRejectedValueOnce(new Error("offline"));
      await renderList();

      vi.mocked(apiCall).mockResolvedValue(
        page([rawChat(1, "Build failing", "2026-06-08T11:30:00Z")]),
      );
      await act(async () => fireEvent.click(screen.getByText("Retry")));

      expect(screen.getByText("Build failing")).toBeDefined();
      expect(screen.queryByText("Unable to load history.")).toBeNull();
    });
  });

  describe("scrolling", () => {
    const firstPage = Array.from({ length: 20 }, (_, i) =>
      rawChat(i + 1, `Chat ${i + 1}`, "2026-06-08T11:30:00Z"),
    );

    test("loads the next page near the bottom", async () => {
      vi.mocked(apiCall).mockResolvedValueOnce(page(firstPage));
      await renderList();

      vi.mocked(apiCall).mockResolvedValueOnce(
        page([rawChat(21, "Chat 21", "2026-06-08T11:30:00Z")]),
      );
      await act(async () => fireEvent.scroll(screen.getByRole("list")));

      expect(apiCall).toHaveBeenLastCalledWith({
        method: "GET",
        path: "chats?limit=20&offset=20",
      });
      expect(screen.getAllByLabelText("Chat History Item")).toHaveLength(21);
    });

    test("does not load more far from the bottom", async () => {
      vi.mocked(apiCall).mockResolvedValueOnce(page(firstPage));
      await renderList();

      const list = screen.getByRole("list");
      Object.defineProperty(list, "scrollHeight", { value: 1000 });
      await act(async () => fireEvent.scroll(list));

      expect(apiCall).toHaveBeenCalledTimes(1);
    });

    test("does not load more after the last page", async () => {
      vi.mocked(apiCall).mockResolvedValueOnce(
        page([rawChat(1, "Only chat", "2026-06-08T11:30:00Z")]),
      );
      await renderList();

      await act(async () => fireEvent.scroll(screen.getByRole("list")));

      expect(apiCall).toHaveBeenCalledTimes(1);
    });

    test("keeps the loaded chats when the next page fails", async () => {
      vi.mocked(apiCall).mockResolvedValueOnce(page(firstPage));
      await renderList();

      vi.mocked(apiCall).mockRejectedValueOnce(new Error("offline"));
      await act(async () => fireEvent.scroll(screen.getByRole("list")));

      expect(screen.getAllByLabelText("Chat History Item")).toHaveLength(20);
      expect(screen.queryByText("Unable to load history.")).toBeNull();
      expect(
        screen.getByText(
          "Failed to load chat history. Please try again later.",
        ),
      ).toBeDefined();
    });
  });

  describe("delete", () => {
    async function deleteFirstChat() {
      vi.mocked(apiCall).mockResolvedValueOnce(
        page([rawChat(1, "Build failing", "2026-06-08T11:30:00Z")]),
      );
      await renderList();

      fireEvent.click(screen.getByTestId("DeleteOutlinedIcon"));
      await act(async () =>
        fireEvent.click(screen.getByTestId("CheckOutlinedIcon")),
      );
    }

    test("removes the chat", async () => {
      vi.mocked(apiCall).mockResolvedValue({ ok: true } as Response);

      await deleteFirstChat();

      expect(apiCall).toHaveBeenLastCalledWith({
        method: "DELETE",
        path: "chats/1",
      });
      expect(screen.queryByText("Build failing")).toBeNull();
      expect(onChatDeleted).toHaveBeenCalledWith(1);
    });

    test("restores the chat when the delete fails", async () => {
      vi.mocked(apiCall).mockRejectedValue(new Error("offline"));

      await deleteFirstChat();

      expect(screen.getByText("Build failing")).toBeDefined();
      expect(onChatDeleted).not.toHaveBeenCalled();
      expect(
        screen.getByText("Unable to delete the chat. It has been restored."),
      ).toBeDefined();
    });
  });

  describe("rename", () => {
    async function renameFirstChat(newTitle: string) {
      vi.mocked(apiCall).mockResolvedValueOnce(
        page([
          rawChat(1, "Build failing", "2026-06-08T11:30:00Z"),
          rawChat(2, "Other chat", "2026-06-08T11:30:00Z"),
        ]),
      );
      await renderList();

      fireEvent.click(screen.getAllByTestId("EditOutlinedIcon")[0]);
      fireEvent.change(screen.getByRole("textbox"), {
        target: { value: newTitle },
      });
      await act(async () =>
        fireEvent.click(screen.getByTestId("CheckOutlinedIcon")),
      );
    }

    test("shows the new title", async () => {
      vi.mocked(apiCall).mockResolvedValue({ ok: true } as Response);

      await renameFirstChat("Pipeline help");

      expect(apiCall).toHaveBeenLastCalledWith({
        method: "PUT",
        path: "chats/1/title",
        payload: { new_title: "Pipeline help" },
      });
      expect(screen.getByText("Pipeline help")).toBeDefined();
      expect(screen.getByText("Other chat")).toBeDefined();
    });

    test("restores the old title when the rename fails", async () => {
      vi.mocked(apiCall).mockRejectedValue(new Error("offline"));

      await renameFirstChat("Pipeline help");

      expect(screen.getByText("Build failing")).toBeDefined();
      expect(screen.getByText("Other chat")).toBeDefined();
      expect(
        screen.getByText(
          "Failed to rename the chat. The original title was restored.",
        ),
      ).toBeDefined();
    });
  });
});
