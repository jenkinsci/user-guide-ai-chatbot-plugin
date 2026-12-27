// @vitest-environment jsdom
import { afterEach, describe, expect, test } from "vitest";
import { resolveChatbotRoot } from "../mount";

afterEach(() => {
  document.body.innerHTML = "";
});

describe("resolveChatbotRoot", () => {
  test("moves the chatbot root out of the Jenkins footer", () => {
    document.body.innerHTML = `
      <div id="footer">
        <div id="jenkins-ai-chatbot-root" data-api-url="/chatbot-api/"></div>
      </div>
    `;
    const chatbotRoot = document.getElementById("jenkins-ai-chatbot-root")!;

    expect(resolveChatbotRoot()).toBe(chatbotRoot);
    expect(chatbotRoot.parentElement).toBe(document.body);
    expect(chatbotRoot.getAttribute("data-api-url")).toBe("/chatbot-api/");
  });

  test("keeps a chatbot root that is already outside the footer in place", () => {
    document.body.innerHTML = `
      <div id="jenkins-ai-chatbot-root"></div>
      <div id="footer"></div>
    `;
    const chatbotRoot = document.getElementById("jenkins-ai-chatbot-root")!;

    expect(resolveChatbotRoot()).toBe(chatbotRoot);
    expect(chatbotRoot.parentElement).toBe(document.body);
  });

  test("falls back to #root on the standalone Vite dev server", () => {
    document.body.innerHTML = `<div id="root"></div>`;

    expect(resolveChatbotRoot()).toBe(document.getElementById("root"));
  });
});
