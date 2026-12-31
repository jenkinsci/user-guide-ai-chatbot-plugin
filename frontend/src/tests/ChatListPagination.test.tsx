// @vitest-environment jsdom
import { afterEach, describe, expect, test, vi } from "vitest";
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
import { ChatEntity } from "../models/models";
import {
  compareChats,
  planPrefixRequests,
  selectDisplayedChats,
  initialChatHistoryState,
} from "../components/Panel/ChatList/chatHistoryState";

vi.mock("../api/api");

interface Row {
  id: number;
  title: string;
  user_id: string;
  created_at: string;
  updated_at: string;
}

const BASE = Date.parse("2026-12-01T00:00:00Z");
const makeRow = (id: number, updatedOffsetMs = id * 60_000): Row => ({
  id,
  title: `Thread ${id}`,
  user_id: "alice",
  created_at: new Date(BASE + id * 60_000).toISOString(),
  updated_at: new Date(BASE + updatedOffsetMs).toISOString(),
});

function sortServer(rows: Row[]) {
  rows.sort((a, b) => {
    const dt = Date.parse(b.updated_at) - Date.parse(a.updated_at);
    return dt !== 0 ? dt : b.id - a.id;
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function setupServer(initial: Row[]) {
  let saved = [...initial];
  sortServer(saved);
  let nextId = Math.max(0, ...saved.map((r) => r.id)) + 1;
  let clock = BASE + 100_000 * 60_000;
  const listRequests: Array<{ offset: number; limit: number }> = [];

  const handle = async ({
    method,
    path,
    payload,
  }: {
    method: string;
    path: string;
    payload?: object;
    signal?: AbortSignal;
  }): Promise<Response> => {
    if (path.startsWith("context/")) {
      return Response.json({ last_upload_at: null });
    }
    if (method === "GET" && path.startsWith("chats?")) {
      const q = new URL(path, "https://local.invalid").searchParams;
      const offset = Number(q.get("offset"));
      const limit = Number(q.get("limit"));
      listRequests.push({ offset, limit });
      return Response.json({
        items: saved.slice(offset, offset + limit),
        total_items: saved.length,
        limit,
        offset,
      });
    }
    if (method === "GET" && /^chats\/\d+\?/.test(path)) {
      return Response.json({ items: [], total_items: 0 });
    }
    if (method === "POST" && path === "chats") {
      clock += 60_000;
      const row: Row = {
        id: nextId++,
        title: (payload as { title: string }).title,
        user_id: "alice",
        created_at: new Date(clock).toISOString(),
        updated_at: new Date(clock).toISOString(),
      };
      saved.unshift(row);
      sortServer(saved);
      return Response.json(row, { status: 201 });
    }
    if (method === "POST" && path === "messages/send") {
      return new Response(
        'data: {"event":"chunk","content":"ok"}\n\ndata: {"event":"done"}\n\n',
      );
    }
    const del = path.match(/^chats\/(\d+)$/);
    if (method === "DELETE" && del) {
      saved = saved.filter((c) => c.id !== Number(del[1]));
      return Response.json({ message: "deleted" });
    }
    const ren = path.match(/^chats\/(\d+)\/title$/);
    if (method === "PUT" && ren) {
      const row = saved.find((c) => c.id === Number(ren[1]));
      if (!row) return new Response(null, { status: 404 });
      clock += 60_000;
      row.title = (payload as { new_title: string }).new_title;
      row.updated_at = new Date(clock).toISOString();
      sortServer(saved);
      return Response.json({ ...row });
    }
    throw new Error(`Unexpected request: ${method} ${path}`);
  };

  return {
    handle,
    getSaved: () => saved,
    setSaved: (next: Row[]) => {
      saved = [...next];
      sortServer(saved);
    },
    listRequests,
  };
}

function renderPanel() {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  return render(
    <Panel
      isOpen
      toggleChat={vi.fn()}
      isDarkMode={false}
      onToggleDarkMode={vi.fn()}
    />,
  );
}

const toggleHistory = () =>
  fireEvent.click(screen.getByTitle("Open History Button"));

const historyList = () =>
  document.querySelector(".chat-list-item-group")!.closest("ul")!;

const renderedIds = () =>
  Array.from(document.querySelectorAll(".chat-list-item-group")).map((el) =>
    Number(el.getAttribute("data-chat-id")),
  );

const renderedTitles = () =>
  Array.from(document.querySelectorAll(".chat-list-item-group")).map(
    (row) =>
      row.querySelector("p")?.textContent?.trim() ??
      row.textContent?.trim() ??
      "",
  );

async function scrollBottom() {
  await act(async () => {
    fireEvent.scroll(historyList());
  });
}

async function deleteViaUi(title: string) {
  const rowEl = screen
    .getByText(title)
    .closest<HTMLElement>(".chat-list-item-group")!;
  const row = within(rowEl);
  fireEvent.click(row.getByTestId("DeleteOutlinedIcon"));
  await act(async () => {
    fireEvent.click(row.getByTestId("CheckOutlinedIcon"));
  });
}

afterEach(() => {
  cleanup();
  vi.mocked(apiCall).mockReset();
  vi.restoreAllMocks();
});

describe("chatHistoryState pure helpers", () => {
  test("planPrefixRequests respects the API limit of 100", () => {
    expect(planPrefixRequests(0)).toEqual([{ offset: 0, limit: 20 }]);
    expect(planPrefixRequests(20)).toEqual([{ offset: 0, limit: 20 }]);
    expect(planPrefixRequests(60)).toEqual([{ offset: 0, limit: 60 }]);
    expect(planPrefixRequests(120)).toEqual([
      { offset: 0, limit: 100 },
      { offset: 100, limit: 20 },
    ]);
    expect(planPrefixRequests(250)).toEqual([
      { offset: 0, limit: 100 },
      { offset: 100, limit: 100 },
      { offset: 200, limit: 50 },
    ]);
  });

  test("compareChats breaks equal updated_at ties by id DESC", () => {
    const a = new ChatEntity(makeRow(10, 5000));
    const b = new ChatEntity(makeRow(25, 5000));
    expect([a, b].sort(compareChats).map((c) => c.id)).toEqual([25, 10]);
  });

  test("selectDisplayedChats deduplicates and never resurrects deleted IDs", () => {
    const state = initialChatHistoryState();
    const r1 = new ChatEntity(makeRow(1));
    const r2 = new ChatEntity(makeRow(2));
    const r3 = new ChatEntity(makeRow(3));
    state.serverChats = [r1, r2, r2, r3];
    state.localCreated.set(2, new ChatEntity(makeRow(2, 999999)));
    state.deletedIds.add(2);
    state.pendingDeletes.add(3);
    expect(selectDisplayedChats(state).map((c) => c.id)).toEqual([1]);
  });
});

describe("Chat History sidebar pagination & reconciliation (#240)", () => {
  test("21 chats control: all 21 unique chats render after scrolling", async () => {
    const server = setupServer(
      Array.from({ length: 21 }, (_, i) => makeRow(i + 1)),
    );
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 21");
    await scrollBottom();
    await screen.findByText("Thread 1");
    expect(renderedIds()).toHaveLength(21);
    expect(new Set(renderedIds()).size).toBe(21);
  });

  test("21 chats: delete newest then scroll renders all 20 remaining chats", async () => {
    const server = setupServer(
      Array.from({ length: 21 }, (_, i) => makeRow(i + 1)),
    );
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 21");
    await deleteViaUi("Thread 21");
    await screen.findByText("Thread 1");
    expect(screen.queryByText("Thread 21")).toBeNull();
    expect(renderedIds()).toHaveLength(20);
    expect(new Set(renderedIds()).size).toBe(20);
  });

  test("23 chats: delete 3 sequentially then scroll renders all 20 remaining chats", async () => {
    const server = setupServer(
      Array.from({ length: 23 }, (_, i) => makeRow(i + 1)),
    );
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 23");
    for (const t of ["Thread 23", "Thread 15", "Thread 8"]) {
      await deleteViaUi(t);
    }
    await scrollBottom();
    await screen.findByText("Thread 1");
    expect(renderedTitles()).toContain("Thread 3");
    expect(renderedTitles()).toContain("Thread 2");
    expect(renderedTitles()).toContain("Thread 1");
    expect(renderedIds()).toHaveLength(20);
    expect(new Set(renderedIds()).size).toBe(20);
  });

  test("21 chats: create while drawer closed, reopen and scroll gives 22 unique chats and 0 key errors", async () => {
    const server = setupServer(
      Array.from({ length: 21 }, (_, i) => makeRow(i + 1)),
    );
    const errSpy = vi.spyOn(console, "error");
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 21");
    toggleHistory();
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Thread 22" },
    });
    await act(async () => {
      fireEvent.click(screen.getByTitle("Send message"));
    });
    toggleHistory();
    await scrollBottom();
    await screen.findByText("Thread 1");
    expect(renderedIds()).toHaveLength(22);
    expect(new Set(renderedIds()).size).toBe(22);
    const dupWarnings = errSpy.mock.calls.filter((c) =>
      String(c[0]).includes("same key"),
    );
    expect(dupWarnings).toHaveLength(0);
  });

  test(
    "60+ loaded chats preserve depth after deleting a chat",
    async () => {
      const server = setupServer(
        Array.from({ length: 65 }, (_, i) => makeRow(i + 1)),
      );
      vi.mocked(apiCall).mockImplementation(server.handle);
      renderPanel();
      toggleHistory();
      await screen.findByText("Thread 65");
      await scrollBottom();
      await screen.findByText("Thread 26");
      await scrollBottom();
      await screen.findByText("Thread 6");
      expect(renderedIds()).toHaveLength(60);

      await deleteViaUi("Thread 65");
      await screen.findByText("Thread 5");
      expect(renderedIds()).toHaveLength(60);
      expect(new Set(renderedIds()).size).toBe(60);
      expect(screen.queryByText("Thread 65")).toBeNull();
    },
    15_000,
  );

  test(
    "more than 100 loaded rows refresh in bounded requests (limit <= 100)",
    async () => {
      const server = setupServer(
        Array.from({ length: 125 }, (_, i) => makeRow(i + 1)),
      );
      vi.mocked(apiCall).mockImplementation(server.handle);
      renderPanel();
      toggleHistory();
      await screen.findByText("Thread 125");
      for (let i = 0; i < 5; i++) {
        await scrollBottom();
      }
      await screen.findByText("Thread 6");
      expect(renderedIds()).toHaveLength(120);

      server.listRequests.length = 0;
      await deleteViaUi("Thread 125");
      await screen.findByText("Thread 5");
      expect(server.listRequests).toEqual([
        { offset: 0, limit: 100 },
        { offset: 100, limit: 20 },
      ]);
      expect(server.listRequests.every((r) => r.limit <= 100)).toBe(true);
      expect(renderedIds()).toHaveLength(120);
      expect(new Set(renderedIds()).size).toBe(120);
    },
    20_000,
  );

  test("stale page response resolving after optimistic delete cannot resurrect row or overwrite state", async () => {
    const server = setupServer(
      Array.from({ length: 25 }, (_, i) => makeRow(i + 1)),
    );
    const stalePage2 = deferred<Response>();
    let firstPage2 = true;
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "GET" && params.path.includes("offset=20") && firstPage2) {
        firstPage2 = false;
        return stalePage2.promise;
      }
      return server.handle(params);
    });
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 25");

    // Start page 2 fetch, do NOT resolve yet.
    await scrollBottom();
    // Delete Thread 25 while page 2 is still in flight.
    await deleteViaUi("Thread 25");
    await screen.findByText("Thread 5");
    expect(screen.queryByText("Thread 25")).toBeNull();

    // Now resolve the obsolete page 2 containing an old snapshot with Thread 25.
    await act(async () => {
      stalePage2.resolve(
        Response.json({
          items: [makeRow(25), makeRow(4), makeRow(3)],
          total_items: 25,
          limit: 20,
          offset: 20,
        }),
      );
    });

    expect(screen.queryByText("Thread 25")).toBeNull();
    expect(renderedIds()).toHaveLength(20);
    expect(new Set(renderedIds()).size).toBe(20);
  });

  test("out-of-order concurrent deletes: one fails, one succeeds, single coalesced refresh", async () => {
    const server = setupServer(
      Array.from({ length: 22 }, (_, i) => makeRow(i + 1)),
    );
    const del22 = deferred<Response>();
    const del21 = deferred<Response>();
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "DELETE" && params.path === "chats/22") {
        return del22.promise;
      }
      if (params.method === "DELETE" && params.path === "chats/21") {
        return del21.promise;
      }
      return server.handle(params);
    });
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 22");

    // Trigger both deletes before either completes.
    for (const title of ["Thread 22", "Thread 21"]) {
      const row = within(
        screen.getByText(title).closest<HTMLElement>(".chat-list-item-group")!,
      );
      fireEvent.click(row.getByTestId("DeleteOutlinedIcon"));
      fireEvent.click(row.getByTestId("CheckOutlinedIcon"));
    }

    server.listRequests.length = 0;

    // Delete 21 succeeds first.
    await act(async () => {
      server.setSaved(server.getSaved().filter((c) => c.id !== 21));
      del21.resolve(Response.json({ message: "deleted" }));
    });
    // Still waiting for delete 22 — no premature refresh yet.
    expect(server.listRequests).toHaveLength(0);

    // Delete 22 fails afterward.
    await act(async () => {
      del22.reject(new Error("HTTP Error: 500"));
    });

    await screen.findByText("Thread 22");
    expect(screen.queryByText("Thread 21")).toBeNull();
    expect(renderedIds()).toHaveLength(20);
    expect(server.listRequests).toEqual([{ offset: 0, limit: 20 }]);
  });

  test("delete succeeds then refresh fails: row stays deleted, usable rows preserved, retry recovers", async () => {
    const server = setupServer(
      Array.from({ length: 22 }, (_, i) => makeRow(i + 1)),
    );
    let failNextRefresh = false;
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "GET" && params.path.startsWith("chats?") && failNextRefresh) {
        failNextRefresh = false;
        throw new Error("HTTP Error: 503");
      }
      return server.handle(params);
    });
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 22");

    failNextRefresh = true;
    await deleteViaUi("Thread 22");

    expect(screen.queryByText("Thread 22")).toBeNull();
    expect(screen.getByText("Thread 21")).not.toBeNull();
    expect(screen.getByText("Unable to refresh history.")).not.toBeNull();

    // Scroll while refresh is failed must NOT trigger stale append.
    const countBeforeScroll = server.listRequests.length;
    await scrollBottom();
    expect(server.listRequests.length).toBe(countBeforeScroll);

    // Clicking Retry recovers cleanly.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    });
    await screen.findByText("Thread 2");
    expect(screen.queryByText("Thread 22")).toBeNull();
    expect(renderedIds()).toHaveLength(20);
  });

  test("two rapid scroll events before rerender issue only one request", async () => {
    const server = setupServer(
      Array.from({ length: 40 }, (_, i) => makeRow(i + 1)),
    );
    const page2 = deferred<Response>();
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "GET" && params.path.includes("offset=20")) {
        server.listRequests.push({ offset: 20, limit: 20 });
        return page2.promise;
      }
      return server.handle(params);
    });
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 40");

    const ul = historyList();
    fireEvent.scroll(ul);
    fireEvent.scroll(ul);
    expect(
      server.listRequests.filter((r) => r.offset === 20),
    ).toHaveLength(1);

    await act(async () => {
      page2.resolve(
        Response.json({
          items: server.getSaved().slice(20, 40),
          total_items: 40,
          limit: 20,
          offset: 20,
        }),
      );
    });
    await screen.findByText("Thread 1");
    expect(renderedIds()).toHaveLength(40);
  });

  test("exact 20 rows, empty history, and deleting the last row", async () => {
    const server = setupServer(
      Array.from({ length: 20 }, (_, i) => makeRow(i + 1)),
    );
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 20");
    // Scroll at exactly 20 hits offset=20 returning empty -> hasMore=false.
    await scrollBottom();
    expect(renderedIds()).toHaveLength(20);
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();

    cleanup();
    const emptyServer = setupServer([]);
    vi.mocked(apiCall).mockImplementation(emptyServer.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("No saved conversations");

    cleanup();
    const oneServer = setupServer([makeRow(1)]);
    vi.mocked(apiCall).mockImplementation(oneServer.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 1");
    await deleteViaUi("Thread 1");
    await screen.findByText("No saved conversations");
  });

  test("rename moves row to top using server updated_at and breaks ties by id DESC", async () => {
    const sameTs = 10_000_000;
    const server = setupServer([
      makeRow(1, sameTs),
      makeRow(2, sameTs),
      makeRow(3, sameTs),
    ]);
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 3");
    expect(renderedIds()).toEqual([3, 2, 1]);

    const rowEl = screen
      .getByText("Thread 1")
      .closest<HTMLElement>(".chat-list-item-group")!;
    fireEvent.click(
      rowEl.querySelector('[data-cy="edit-chat-history-item-title"]')!,
    );
    const input = rowEl.querySelector<HTMLInputElement>(
      '[data-cy="edit-chat-history-item-title-input"]',
    )!;
    fireEvent.change(input, { target: { value: "Thread 1 Renamed" } });
    await act(async () => {
      fireEvent.click(
        rowEl.querySelector('[data-cy="confirm-edit-chat-history-item-title"]')!,
      );
    });
    await screen.findByText("Thread 1 Renamed");
    expect(renderedIds()).toEqual([1, 3, 2]);
  });

  test("unmount while page request is pending ignores stale completion cleanly", async () => {
    const pending = deferred<Response>();
    vi.mocked(apiCall).mockImplementation(async () => pending.promise);
    const { container, unmount } = renderPanel();
    toggleHistory();
    unmount();
    await act(async () => {
      pending.resolve(
        Response.json({
          items: [makeRow(1)],
          total_items: 1,
          limit: 20,
          offset: 0,
        }),
      );
    });
    expect(container.innerHTML).toBe("");
  });

  test("visible anchor capture adjusts scrollTop when a row above moves/deletes", async () => {
    const server = setupServer(
      Array.from({ length: 21 }, (_, i) => makeRow(i + 1)),
    );
    vi.mocked(apiCall).mockImplementation(server.handle);
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 21");

    const ul = historyList();
    Object.defineProperty(ul, "clientHeight", { value: 200, configurable: true });
    Object.defineProperty(ul, "scrollHeight", { value: 1000, configurable: true });
    ul.scrollTop = 100;
    ul.getBoundingClientRect = () =>
      ({ top: 0, bottom: 200, left: 0, right: 300, width: 300, height: 200, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;

    const row21 = ul.querySelector<HTMLElement>('[data-chat-id="21"]')!;
    const row20 = ul.querySelector<HTMLElement>('[data-chat-id="20"]')!;
    let row20Top = 50;
    row21.getBoundingClientRect = () =>
      ({ top: 0, bottom: 50, left: 0, right: 300, width: 300, height: 50, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
    row20.getBoundingClientRect = () =>
      ({ top: row20Top, bottom: row20Top + 50, left: 0, right: 300, width: 300, height: 50, x: 0, y: row20Top, toJSON: () => ({}) }) as DOMRect;

    // Simulate row 20 shifting up by 50px after deleting row 21.
    const origDelete = server.handle;
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "DELETE") {
        row20Top = 0;
      }
      return origDelete(params);
    });

    await deleteViaUi("Thread 21");
    expect(ul.scrollTop).toBe(50);
  });

  test("creating a chat while scrolled drawer is closed preserves anchor on reopen", async () => {
    const server = setupServer(
      Array.from({ length: 21 }, (_, i) => makeRow(i + 1)),
    );
    const origHandle = server.handle;
    let row21Top = 0;
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "POST" && params.path === "chats") {
        row21Top = 50;
      }
      return origHandle(params);
    });
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 21");

    const ul = historyList();
    Object.defineProperty(ul, "clientHeight", { value: 200, configurable: true });
    Object.defineProperty(ul, "scrollHeight", { value: 1000, configurable: true });
    ul.scrollTop = 100;
    ul.getBoundingClientRect = () =>
      ({ top: 0, bottom: 200, left: 0, right: 300, width: 300, height: 200, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;

    const row21 = ul.querySelector<HTMLElement>('[data-chat-id="21"]')!;
    row21.getBoundingClientRect = () =>
      ({ top: row21Top, bottom: row21Top + 50, left: 0, right: 300, width: 300, height: 50, x: 0, y: row21Top, toJSON: () => ({}) }) as DOMRect;

    // Close drawer while scrolled down.
    toggleHistory();

    // Send a new chat while drawer is closed.
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Thread 22" },
    });
    await act(async () => {
      fireEvent.click(screen.getByTitle("Send message"));
    });

    // Reopen drawer: scrollTop should shift by +50 to keep Thread 21 anchored.
    toggleHistory();
    await within(ul).findByText("Thread 22");
    expect(ul.scrollTop).toBe(150);
  });

  test("creating a chat while drawer is closed at top keeps scrollTop at 0", async () => {
    const server = setupServer(
      Array.from({ length: 21 }, (_, i) => makeRow(i + 1)),
    );
    const origHandle = server.handle;
    let row21Top = 0;
    vi.mocked(apiCall).mockImplementation(async (params) => {
      if (params.method === "POST" && params.path === "chats") {
        row21Top = 50;
      }
      return origHandle(params);
    });
    renderPanel();
    toggleHistory();
    await screen.findByText("Thread 21");

    const ul = historyList();
    Object.defineProperty(ul, "clientHeight", { value: 200, configurable: true });
    Object.defineProperty(ul, "scrollHeight", { value: 1000, configurable: true });
    ul.scrollTop = 0;
    ul.getBoundingClientRect = () =>
      ({ top: 0, bottom: 200, left: 0, right: 300, width: 300, height: 200, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;

    const row21 = ul.querySelector<HTMLElement>('[data-chat-id="21"]')!;
    row21.getBoundingClientRect = () =>
      ({ top: row21Top, bottom: row21Top + 50, left: 0, right: 300, width: 300, height: 50, x: 0, y: row21Top, toJSON: () => ({}) }) as DOMRect;

    // Close drawer while at top.
    toggleHistory();

    // Send a new chat while drawer is closed.
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Thread 22" },
    });
    await act(async () => {
      fireEvent.click(screen.getByTitle("Send message"));
    });

    // Reopen drawer: scrollTop stays 0 so Thread 22 is visible at the top.
    toggleHistory();
    await within(ul).findByText("Thread 22");
    expect(ul.scrollTop).toBe(0);
  });
});
