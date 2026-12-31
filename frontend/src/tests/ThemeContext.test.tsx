// @vitest-environment jsdom
import { describe, expect, test, vi, afterEach, beforeEach } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ColorModeProvider, useColorMode } from "../theme/ThemeContext";

function ModeButton() {
  const { mode, toggleColorMode } = useColorMode();
  return <button onClick={toggleColorMode}>{mode}</button>;
}

function fakeDarkTheme(isDark: boolean) {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: isDark }));
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Color mode provider", () => {
  test("uses the theme saved in localStorage", () => {
    localStorage.setItem("theme", "dark");
    fakeDarkTheme(false);

    render(
      <ColorModeProvider>
        <ModeButton />
      </ColorModeProvider>,
    );

    expect(screen.getByRole("button").textContent).toBe("dark");
  });

  test("follows a dark theme system preference when nothing is saved", () => {
    fakeDarkTheme(true);

    render(
      <ColorModeProvider>
        <ModeButton />
      </ColorModeProvider>,
    );

    expect(screen.getByRole("button").textContent).toBe("dark");
  });

  test("follows a light theme system preference when nothing is saved", () => {
    fakeDarkTheme(false);

    render(
      <ColorModeProvider>
        <ModeButton />
      </ColorModeProvider>,
    );

    expect(screen.getByRole("button").textContent).toBe("light");
  });

  test("toggles the mode and saves it", () => {
    fakeDarkTheme(false);
    render(
      <ColorModeProvider>
        <ModeButton />
      </ColorModeProvider>,
    );

    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByRole("button").textContent).toBe("dark");
    expect(localStorage.getItem("theme")).toBe("dark");

    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByRole("button").textContent).toBe("light");
    expect(localStorage.getItem("theme")).toBe("light");
  });
});

describe("useColorMode", () => {
  test("defaults to light outside the provider", () => {
    render(<ModeButton />);

    fireEvent.click(screen.getByRole("button"));

    expect(screen.getByRole("button").textContent).toBe("light");
  });
});
