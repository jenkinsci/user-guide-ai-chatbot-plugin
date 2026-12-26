// @vitest-environment jsdom
import { afterEach, describe, expect, test, vi } from "vitest";
import { apiCall, proxyApiCall } from "../api/api";

//creating a function to avoid writing the same thing again and again.
function fixRoot(attributes: string) {
  document.body.innerHTML = `<div id="jenkins-ai-chatbot-root" ${attributes}></div>`;
}
function stubFetch(res: object) {
  const mockFetch = vi.fn().mockResolvedValue(res);
  vi.stubGlobal("fetch", mockFetch);
  return mockFetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("proxyApiCall", () => {
  test("builds the url from the data-api-url and the path", async () => {
    fixRoot('data-api-url="/jenkins/chatbot/"');
    const mockFetch = stubFetch({ ok: true });

    await proxyApiCall({ method: "GET", path: "chats" });

    expect(mockFetch.mock.calls[0][0]).toBe("/jenkins/chatbot/chats");
  });

  test("sends the crumb from data-crumb-header and data-crumb-value", async () => {
    fixRoot('data-crumb-header="X-Test-Crumb" data-crumb-value="jenkins"');
    const mockFetch = stubFetch({ ok: true });

    await proxyApiCall({ method: "GET", path: "chats" });

    expect(mockFetch.mock.calls[0][1].headers["X-Test-Crumb"]).toBe("jenkins");
  });
  test("uses Jenkins-Crumb when there is no crumb header", async () => {
    fixRoot('data-crumb-value="jenkins"');
    const mockFetch = stubFetch({ ok: true });

    await proxyApiCall({ method: "GET", path: "chats" });
    expect(mockFetch.mock.calls[0][1].headers["Jenkins-Crumb"]).toBe("jenkins");
  });
  test("sends the payload as JSON", async () => {
    fixRoot('data-api-url = "/jenkins/chatbot/"');
    const mockFetch = stubFetch({ ok: true });

    await proxyApiCall({
      method: "POST",
      path: "chats",
      payload: { title: "Hello, Jenkins!" },
    });
    expect(mockFetch.mock.calls[0][1].body).toBe(
      JSON.stringify({ title: "Hello, Jenkins!" }),
    );
  });
  test("doesn't send a body without a payload", async () => {
    fixRoot('data-api-url = "/jenkins/chatbot/"');
    const mockFetch = stubFetch({ ok: true });
    await proxyApiCall({ method: "GET", path: "chats" });

    expect(mockFetch.mock.calls[0][1].body).toBeUndefined();
  });
  test("throws a non OK response", async () => {
    fixRoot('data-api-url = "/jenkins/chatbot/"');
    stubFetch({ ok: false, status: 500 });
    vi.spyOn(console, "error").mockImplementation(() => {});

    await expect(
      proxyApiCall({ method: "GET", path: "chats" }),
    ).rejects.toThrow("HTTP Error: 500");
  });
  test("throws a network error", async () => {
    fixRoot('data-api-url="/jenkins/chatbot/"');
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    vi.spyOn(console, "error").mockImplementation(() => {});

    await expect(
      proxyApiCall({ method: "GET", path: "chats" }),
    ).rejects.toThrow("offline");
  });
});

describe("apiCall", () => {
  test("sends the dev URL and the dummy token outside production", async () => {
    vi.stubEnv("VITE_DEV_API_URL", "http://localhost:8000/");
    vi.stubEnv("VITE_DUMMY_JWT_KEY", "k");
    const fetchMock = stubFetch({ ok: true });

    await apiCall({ method: "GET", path: "chats" });

    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/chats");
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer k");
  });

  test("sends the payload as JSON outside production", async () => {
    vi.stubEnv("VITE_DEV_API_URL", "http://localhost:8000/");
    const fetchMock = stubFetch({ ok: true });

    await apiCall({
      method: "POST",
      path: "chats",
      payload: { title: "Hello Jenkins!" },
    });

    expect(fetchMock.mock.calls[0][1].body).toBe(
      JSON.stringify({ title: "Hello Jenkins!" }),
    );
  });

  test("throws on a non OK response outside production", async () => {
    vi.stubEnv("VITE_DEV_API_URL", "http://localhost:8000/");
    stubFetch({ ok: false, status: 404 });
    vi.spyOn(console, "error").mockImplementation(() => {});

    await expect(apiCall({ method: "GET", path: "chats" })).rejects.toThrow(
      "HTTP Error: 404",
    );
  });

  test("uses the proxy in production", async () => {
    vi.stubEnv("PROD", true);
    fixRoot('data-api-url="/jenkins/chatbot/"');
    const fetchMock = stubFetch({ ok: true });

    await apiCall({ method: "GET", path: "chats" });

    expect(fetchMock.mock.calls[0][0]).toBe("/jenkins/chatbot/chats");
  });
});
