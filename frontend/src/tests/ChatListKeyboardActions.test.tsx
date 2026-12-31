// @vitest-environment jsdom
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import ChatListItem from "../components/Panel/ChatList/ChatListItem";
import { ChatEntity } from "../models/models";

afterEach(cleanup);

test("reveals actions when keyboard focus moves into an unselected chat row", () => {
  const chat = new ChatEntity({
    id: 1,
    user_id: "user",
    title: "Saved chat",
    created_at: "2026-06-07T10:00:00Z",
    updated_at: "2026-06-07T10:00:00Z",
  });
  render(
    <>
      <ChatListItem
        chat={chat}
        isActive={false}
        formattedDate="Jun 7"
        onSelectChat={vi.fn()}
        onEditChatTitle={vi.fn()}
        onDeleteChat={vi.fn()}
      />
      <button type="button">Next control</button>
    </>,
  );

  const row = screen.getByRole("button", { name: "Chat History Item" });
  const [rename, remove] = within(row).getAllByRole("button");
  const actions = rename.parentElement!;

  act(() => row.focus());
  expect(getComputedStyle(actions).opacity).toBe("0");

  act(() => rename.focus());
  expect(getComputedStyle(actions).opacity).toBe("1");

  act(() => remove.focus());
  expect(getComputedStyle(actions).opacity).toBe("1");

  act(() => screen.getByRole("button", { name: "Next control" }).focus());
  expect(getComputedStyle(actions).opacity).toBe("0");
});
