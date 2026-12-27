/**
 * Jenkins renders PageDecorator footer.jelly inside `#footer`, which Jenkins core
 * hides with `display: none` at viewport widths of 767px or less. The React root
 * must live outside `#footer` so the chatbot button and panel stay accessible
 * on narrow screens.
 */
export function resolveChatbotRoot(): HTMLElement {
  const chatbotRoot = document.getElementById("jenkins-ai-chatbot-root");
  if (chatbotRoot) {
    if (chatbotRoot.closest("#footer")) {
      document.body.appendChild(chatbotRoot);
    }
    return chatbotRoot;
  }
  // Standalone Vite dev server uses #root from index.html.
  return document.getElementById("root")!;
}
