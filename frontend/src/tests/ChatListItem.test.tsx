// @vitest-environment jsdom
import { afterEach, describe, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ChatListItem from "../components/Panel/ChatList/ChatListItem";
import { ChatEntity } from "../models/models";

const chat = new ChatEntity({
  id: 6,
  user_id: "chatbot",
  title: "Build failing",
  created_at: "2026-06-07T11:30:00Z",
  updated_at: "2026-06-07T11:30:00Z",
});

function renderItem(isActive = false) {
  const props = {
    onSelectChat: vi.fn(),
    onEditChatTitle: vi.fn(),
    onDeleteChat: vi.fn(),
  };
  render(
    <ChatListItem
      chat={chat}
      isActive={isActive}
      formattedDate="11:30"
      {...props}
    />,
  );
  return props;
}

afterEach(cleanup);

describe("ChatListItem", () => {
  test("shows the title and the date", () => {
    renderItem();

    expect(screen.getByText("Build failing")).toBeDefined();
    expect(screen.getByText("11:30")).toBeDefined();
  });

  test("marks the active chat as selected", () => {
    renderItem(true);

    expect(
      screen
        .getByLabelText("Chat History Item")
        .classList.contains("Mui-selected"),
    ).toBe(true);
  });

  test("selects the chat when clicked", () => {
    const { onSelectChat } = renderItem();

    fireEvent.click(screen.getByText("Build failing"));

    expect(onSelectChat).toHaveBeenCalledWith(chat);
  });

  describe("rename", () => {
    test("opens an input with the current title", () => {
      renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));

      expect(screen.getByRole("textbox")).toHaveProperty(
        "value",
        "Build failing",
      );
    });

    test("saves the trimmed title on Enter", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      const input = screen.getByRole("textbox");
      fireEvent.change(input, { target: { value: "  Pipeline help  " } });
      fireEvent.keyDown(input, { key: "Enter" });

      expect(onEditChatTitle).toHaveBeenCalledWith(6, "Pipeline help");
      expect(screen.queryByRole("textbox")).toBeNull();
    });

    test("saves the title with the check button", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      fireEvent.change(screen.getByRole("textbox"), {
        target: { value: "Pipeline help" },
      });
      fireEvent.click(screen.getByTestId("CheckOutlinedIcon"));

      expect(onEditChatTitle).toHaveBeenCalledWith(6, "Pipeline help");
    });

    test("does not save an empty title", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      fireEvent.change(screen.getByRole("textbox"), {
        target: { value: "   " },
      });
      fireEvent.click(screen.getByTestId("CheckOutlinedIcon"));

      expect(onEditChatTitle).not.toHaveBeenCalled();
      expect(screen.getByText("Build failing")).toBeDefined();
    });

    test("does not save an unchanged title", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      fireEvent.click(screen.getByTestId("CheckOutlinedIcon"));

      expect(onEditChatTitle).not.toHaveBeenCalled();
    });

    test("cancels on Escape", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      const input = screen.getByRole("textbox");
      fireEvent.change(input, { target: { value: "Something else" } });
      fireEvent.keyDown(input, { key: "Escape" });

      expect(onEditChatTitle).not.toHaveBeenCalled();
      expect(screen.getByText("Build failing")).toBeDefined();
    });

    test("cancels with the X button", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      fireEvent.change(screen.getByRole("textbox"), {
         target: { value: "Something else" },
       });
      fireEvent.click(screen.getByTestId("CloseOutlinedIcon"));

      expect(onEditChatTitle).not.toHaveBeenCalled();
      expect(screen.queryByRole("textbox")).toBeNull();
    });

    test("ignores other keys", () => {
      const { onEditChatTitle } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      fireEvent.keyDown(screen.getByRole("textbox"), { key: "a" });

      expect(onEditChatTitle).not.toHaveBeenCalled();
      expect(screen.getByRole("textbox")).toBeDefined();
    });

    test("does not select the chat while renaming", () => {
      const { onSelectChat } = renderItem();

      fireEvent.click(screen.getByTestId("EditOutlinedIcon"));
      fireEvent.click(screen.getByRole("textbox"));
      fireEvent.click(screen.getByLabelText("Chat History Item"));

      expect(onSelectChat).not.toHaveBeenCalled();
    });
  });

  describe("delete", () => {
    test("asks for confirmation first", () => {
      const { onDeleteChat } = renderItem();

      fireEvent.click(screen.getByTestId("DeleteOutlinedIcon"));

      expect(screen.getByText("Confirm deletion?")).toBeDefined();
      expect(onDeleteChat).not.toHaveBeenCalled();
    });

    test("deletes the chat with the check button", () => {
      const { onDeleteChat } = renderItem();

      fireEvent.click(screen.getByTestId("DeleteOutlinedIcon"));
      fireEvent.click(screen.getByTestId("CheckOutlinedIcon"));

      expect(onDeleteChat).toHaveBeenCalledWith(6);
      expect(screen.queryByText("Confirm deletion?")).toBeNull();
    });

    test("cancels with the X button", () => {
      const { onDeleteChat } = renderItem();

      fireEvent.click(screen.getByTestId("DeleteOutlinedIcon"));
      fireEvent.click(screen.getByTestId("CloseOutlinedIcon"));

      expect(onDeleteChat).not.toHaveBeenCalled();
      expect(screen.getByText("Build failing")).toBeDefined();
    });

    test("does not select the chat while confirming", () => {
      const { onSelectChat } = renderItem();

      fireEvent.click(screen.getByTestId("DeleteOutlinedIcon"));
      fireEvent.click(screen.getByText("Confirm deletion?"));

      expect(onSelectChat).not.toHaveBeenCalled();
    });
  });
});
