// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import ChatListItem from "../components/Panel/ChatList/ChatListItem";
import { ChatEntity } from "../models/models";

afterEach(cleanup);

test("unselected chat actions stay visible while Rename or Delete has focus", () => {
  const chat = new ChatEntity({
    id: 1,
    user_id: "user",
    title: "Saved chat",
    created_at: "2026-01-01",
    updated_at: "2026-01-01",
  });
  render(
    <ChatListItem
      chat={chat}
      formattedDate="Jan 1"
      isActive={false}
      onSelectChat={vi.fn()}
      onEditChatTitle={vi.fn()}
      onDeleteChat={vi.fn()}
    />,
  );

  const rename = screen.getByRole("button", { name: "Rename" });
  const remove = screen.getByRole("button", { name: "Delete" });
  const actions = rename.closest(".chat-actions")!;
  expect(getComputedStyle(actions).opacity).toBe("0");

  act(() => rename.focus());
  expect(getComputedStyle(actions).opacity).toBe("1");
  act(() => remove.focus());
  expect(getComputedStyle(actions).opacity).toBe("1");
  act(() => remove.blur());
  expect(getComputedStyle(actions).opacity).toBe("0");
});
