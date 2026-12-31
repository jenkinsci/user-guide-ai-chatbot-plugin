// @vitest-environment jsdom
import { describe, expect, test, vi, afterEach } from "vitest";
import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
} from "@testing-library/react";
import { ChatTools } from "../components/Panel/ChatView/ChatFooter/ChatTools";
import { apiCall } from "../api/api";

vi.mock("../api/api", () => ({ apiCall: vi.fn() }));

function mockLastUpload(lastUploadAt: string | null) {
  vi.mocked(apiCall).mockResolvedValue({
    json: async () => ({ last_upload_at: lastUploadAt }),
  } as Response);
}

async function renderTools(
  activeChatId: number | null,
  onUploadContext = vi.fn().mockResolvedValue(true),
) {
  await act(async () => {
    render(
      <ChatTools
        activeChatId={activeChatId}
        currentPageName="Dashboard"
        onUploadContext={onUploadContext}
      />,
    );
  });
  return onUploadContext;
}

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("ChatTools", () => {
  test("shows the page name", async () => {
    await renderTools(null);

    expect(screen.getByText("Dashboard")).toBeDefined();
  });

  describe("last upload", () => {
    test("does not ask the backend without an active chat", async () => {
      await renderTools(null);

      expect(apiCall).not.toHaveBeenCalled();
      expect(screen.getByText("Upload Context")).toBeDefined();
    });

    test("shows when the context was last uploaded", async () => {
      mockLastUpload("2026-06-07T11:30:00Z");

      await renderTools(5);

      expect(apiCall).toHaveBeenCalledWith({
        method: "GET",
        path: "context/5/last-upload",
      });
      expect(screen.getByText(/^Updated at /)).toBeDefined();
    });

    test("keeps the upload label even if nothing was uploaded yet", async () => {
      mockLastUpload(null);

      await renderTools(5);

      expect(screen.getByText("Upload Context")).toBeDefined();
    });

    test("keeps the upload label when the request fails", async () => {
      vi.spyOn(console, "log").mockImplementation(() => {});
      vi.mocked(apiCall).mockRejectedValue(new Error("HTTP Error: 500"));

      await renderTools(5);

      expect(screen.getByText("Upload Context")).toBeDefined();
    });
  });

  describe("uploading", () => {
    test("shows a tick for two seconds, then the upload time", async () => {
      vi.useFakeTimers();
      const onUploadContext = await renderTools(null);

      await act(async () => fireEvent.click(screen.getByRole("button")));

      expect(onUploadContext).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Uploaded!")).toBeDefined();

      act(() => vi.advanceTimersByTime(2000));

      expect(screen.getByText(/^Updated at /)).toBeDefined();
    });

    test("shows a spinner and disables the button while uploading", async () => {
      let finishUpload!: (uploaded: boolean) => void;
      await renderTools(
        null,
        vi.fn(
          () => new Promise<boolean>((resolve) => (finishUpload = resolve)),
        ),
      );

      fireEvent.click(screen.getByRole("button"));
      expect(screen.getByText("Uploading...")).toBeDefined();
      expect(screen.getByRole("button").getAttribute("aria-disabled")).toBe(
        "true",
      );

      await act(async () => finishUpload(true));
      expect(screen.getByText("Uploaded!")).toBeDefined();
    });

    test("goes back to the upload label when nothing was uploaded", async () => {
      await renderTools(null, vi.fn().mockResolvedValue(false));

      await act(async () => fireEvent.click(screen.getByRole("button")));

      expect(screen.getByText("Upload Context")).toBeDefined();
    });

    test("goes back to the upload label when the upload fails", async () => {
      const consoleError = vi
        .spyOn(console, "error")
        .mockImplementation(() => {});
      await renderTools(null, vi.fn().mockRejectedValue(new Error("boom")));

      await act(async () => fireEvent.click(screen.getByRole("button")));

      expect(consoleError).toHaveBeenCalledWith(
        "Failed to upload context:",
        expect.any(Error),
      );
      expect(screen.getByText("Upload Context")).toBeDefined();
    });
  });
});
