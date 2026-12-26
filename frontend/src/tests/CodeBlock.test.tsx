// @vitest-environment jsdom
import { afterEach, describe, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import CodeBlock from "../components/Panel/ChatView/ChatContent/Message/CodeBlock";
import { copyText } from "../components/Panel/ChatView/ChatContent/Message/copyText";

vi.mock("../components/Panel/ChatView/ChatContent/Message/copyText", () => ({
  copyText: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("CodeBlock", () => {
  test("shows the language", () => {
    render(<CodeBlock code="Hi Jenkins" language="bash" />);

    expect(screen.getByText("bash")).toBeDefined();
    expect(screen.getByText("Hi Jenkins")).toBeDefined();
  });
  test("shows code when there is no language", () => {
    render(<CodeBlock code="Hi Jenkins" language="" />);
    expect(screen.getByText("Hi Jenkins")).toBeDefined();
    expect(screen.getByText("code")).toBeDefined();
  });
  test("copies the code and shows a check icon for 1.5 seconds", async () => {
    vi.useFakeTimers();
    vi.mocked(copyText).mockResolvedValue(true);
    render(<CodeBlock code="Hi Jenkins" language="bash" />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("ContentCopyIcon"));
    });

    expect(copyText).toHaveBeenCalledWith("Hi Jenkins");
    expect(screen.getByTestId("CheckIcon")).toBeDefined();

    act(() => vi.advanceTimersByTime(1500));

    expect(screen.getByTestId("ContentCopyIcon")).toBeDefined();
  });

  test("keeps the copy icon same when copying fails", async () => {
    vi.mocked(copyText).mockResolvedValue(false);
    render(<CodeBlock code="Hi Jenkins" />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("ContentCopyIcon"));
    });

    expect(screen.queryByTestId("CheckIcon")).toBeNull();
  });
});
