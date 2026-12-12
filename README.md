# AI Chatbot to Guide User Workflow

## Introduction

This plugin is an AI-powered chatbot powered by an agent that aims to help both novice and experienced Jenkins users by minimizing debugging and setup time. The agent features several tools to retrieve current Jenkins context, such as build logs and pipeline configurations, and also includes a Hybrid Retriever that searches the official documentation and community discussions to provide the user with precise root cause analysis and concrete solutions. Architecturally, it uses a decoupled FastAPI backend, ensuring zero computational overhead on the Jenkins Controller. The system is extremely flexible: it is designed with a privacy-first approach, optimized for on-premises open-source LLMs (using Ollama), and supports integration with third-party APIs.

> **Note**: The plugin was developed 🛠️ as part of a Google Summer of Code 2026 ☀️ project.

**Question**: Do you know why the build failed?

![Failed build troubleshooting](docs/_static/gif/BUILD_FAILED.gif)


**Question**: How can I install a new plugin?

![Installing new plugins](docs/_static/gif/NEW_PLUGIN.gif)

The chatbot button sits in the bottom right corner of every Jenkins page. If you open it from a job and click **Upload Context**, the chatbot will know which job you are looking at. To ask "Why did this build fail?" without pasting the log, open the specific build page and click **Upload Context** there. To answer the query the agent can:

- Read the build log and job configuration
- Check the details of the Jenkins instance and the list of installed plugins
- Browse the files in the job workspace

The chats are saved. You can go back to the old one, rename it, delete it, or edit and retry a question.

### How it works

![Plugin Architecture](docs/_static/images/plugin-architecture.png)

The plugin has three parts: a chat UI in the browser, a Java plugin on the Jenkins controller, and a Python backend that runs the agent.

**Chat UI (React)**: `GlobalAiDecorator` is a Jenkins page decorator which adds `footer.jelly` to every page and the footer loads the chat button and the panel. The UI is built with Vite during the Maven build and packed into `.hpi`.

**Jenkins Controller (Java)**: The browser never talks to the backend directly. Every request goes to `/chatbot-api/` on the controller (`ChatbotApiAction`), which forwards it to the backend with a JWT signed with a shared key. On its way, it adds context about which page the user is on, such as job or build.
The backend URL and the secret key are set in **Manage Jenkins > System > AI Chatbot Settings**.

**Backend (Python)**: The FastAPI server runs the agent in its own process, so none of the LLM work lands on the Jenkins controller. Two databases are used:

- PostgreSQL stores chat history and the agent's LangGraph checkpoints.
- Qdrant stores the indexed docs and community threads, plus logs of failed builds.

The agent is built with LangGraph and uses two LLMs (router and final). The router LLM decides which tool to call next and the final LLM writes the answer that the user sees. They can be the same model, from Groq, OpenAI, Anthropic, or a local model through Ollama.

The vector DB starts empty. A separate pipeline in `backend/data/` fills it from four sources: the Jenkins docs, plugin docs, community.jenkins.io topics and r/jenkinsci threads. It splits them into chunks and stores their embeddings.

## Getting started

### User tutorial
Here you can find a tutorial on how to quickly install and configure the plugin: [User Guide](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/user-guide/index.html)

The setup in short:

- Install the plugin from Manage Jenkins > Plugins > Available plugins (search for "AI Chatbot to Guide User Workflow").
- Fork and clone the repository and copy `backend/.env.prod.example` to `backend/.env.prod`. Set `JENKINS_URL`, `JWT_SECRET_KEY` and the LLM settings. Replace the placeholder PostgreSQL and Qdrant secrets: keep the password in `POSTGRES_URL` consistent with `POSTGRES_PASSWORD`, and set `QDRANT_SECRET_KEY` and `QDRANT__SERVICE__API_KEY` to the same new secret.
- For a minimal setup, set `ENABLE_RERANKING="False"` in `backend/.env.prod` unless you have configured a reachable reranker service.
- Run `python run.py prod` from the `backend` folder. This starts the backend, PostgreSQL and Qdrant in Docker.
- In **Manage Jenkins > System > AI Chatbot Settings**, set the backend URL and choose a credential with the same value as `JWT_SECRET_KEY`.
- Load the Jenkins docs with `docker exec fastapi_backend python -m data.manager --sources jenkins_docs`.
- Restart Jenkins and the chat button shows up.

The [Quick Installation](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/user-guide/quick-installation.html) guide goes through each step in detail, and [Configuration](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/user-guide/configuration.html) explains the other data sources, the reranker, contextual retrieval and tracing with Langfuse or LangSmith.

### Contributor Docs
If you would like to contribute to the plugin, you can find the documentation here.: [Developer Docs](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/developer-docs/index.html)

The Java plugin is in `src/`, the React UI in `frontend/` and the FastAPI backend, agent and data pipeline in `backend/`. End-to-end tests live in `e2e/`, and `docs/` is the source of the documentation site.

To work you need JDK 21 or newer, Maven, Python 3.12 or newer and Docker. Node.js is needed for the frontend dev server, because Maven downloads its own copy for the build. The [Development Guide](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/developer-docs/developing.html) shows how to start Jenkins and the backend locally, and the [Testing Guide](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/developer-docs/testing.html) covers the test suites.

## Contributing

Refer to our [contribution guidelines](https://github.com/jenkinsci/.github/blob/master/CONTRIBUTING.md)

## LICENSE

Licensed under MIT, see [LICENSE](LICENSE.md)

