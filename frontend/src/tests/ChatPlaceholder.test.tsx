// @vitest-environment jsdom
import { describe, expect, test, vi, afterEach } from "vitest";
import { cleanup, render, fireEvent, screen } from "@testing-library/react";
import { ChatPlaceholder } from "../components/Panel/ChatView/ChatPlaceholder/ChatPlaceholder";

afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});

describe("ChatPlaceholder", () => {
  test("sends the prompt of the clicked suggestion", () => {
    const clickedSuggestion = vi.fn();
    render(<ChatPlaceholder onSuggestionClick={clickedSuggestion} />);

    fireEvent.click(
      screen.getByText("Do you know why my build isn't working?"),
    );

    expect(clickedSuggestion).toHaveBeenCalledWith(
      "Do you know why my build isn't working?",
    );
  });

  test("shows four suggestions", () => {
    render(<ChatPlaceholder onSuggestionClick={vi.fn()} />);

    expect(screen.getAllByRole("button")).toHaveLength(4);
  });

  test("loads the logo from data-plugin-base-url when it is set", () => {
    document.body.innerHTML =
      '<div id="jenkins-ai-chatbot-root" data-plugin-base-url="/jenkins/plugin/chatbot"></div>';
    render(<ChatPlaceholder onSuggestionClick={vi.fn()} />);

    expect(screen.getByAltText("Jenkins Logo").getAttribute("src")).toBe(
      "/jenkins/plugin/chatbot/images/jenkins_logo.png",
    );
  });

  test("uses a relative logo path without data-plugin-base-url", () => {
    render(<ChatPlaceholder onSuggestionClick={vi.fn()} />);

    expect(screen.getByAltText("Jenkins Logo").getAttribute("src")).toBe(
      "images/jenkins_logo.png",
    );
  });
});
