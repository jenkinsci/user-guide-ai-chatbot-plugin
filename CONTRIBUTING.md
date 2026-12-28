# Contributing

The guide covers how to setup and contribute to the AI Chatbot plugin, run it's tests. The plugin has three parts that you can work on separately: the Jenkins plugin in Java (`src/`), the chat panel in React (`frontend/`), and the agent backend in Python (`backend/`).

## Where to start

| If you want to work on | It is in |
|---|---|
| The chat UI | `frontend/src/components/` |
| The agent, its prompts and tools | `backend/agent/` |
| A data source (collecting, cleaning, chunking) | `backend/data/` |
| How the plugin talks to Jenkins | `src/main/java/io/jenkins/plugins/chatbot/` |
| The documentation site | `docs/` (Sphinx) |

The [Developer Docs](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/developer-docs/index.html) explain each of these in more detail.

## Useful links

- [User Guide](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/user-guide/index.html): install and configure the plugin
- [Developer Docs](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/developer-docs/index.html): how the agent, retriever and data pipeline work
- [AI Usage Policy for Jenkins Contributions](https://www.jenkins.io/projects/gsoc/ai-usage-policy/)

## Prerequisites
| Tool | Version | Check with |
|---|---|---|
| Java | 21 or 25 | `java -version` |
| Maven | 3.9+ | `mvn -v` |
| Python | 3.12 to 3.14 (CI tests 3.12 and 3.14). `run.py install` builds the backend's virtualenv with it, and 3.15 isn't supported yet | `python --version` |
| Node.js | 22.x (22.13.0+) or 24.x (only for UI work) | `node -v` |
| Docker | any recent, with Compose | `docker compose version` |

## Notes by Operating System
- **Windows:** use native Windows CPython 3.12, 3.13, or 3.14 for the backend. In PowerShell, run `(Get-Command python).Source` to check the interpreter path and `python --version` to check its version. MSYS2/MinGW Python creates `.venv\bin\python.exe`, but `run.py install` expects `.venv\Scripts\python.exe` and fails with `[WinError 2]`.
  If `python` points to MSYS2/MinGW or an unsupported version, run `py -0` to list the versions available through the Python launcher. Pick an installed native version from the supported range. For example, if 3.12 is listed, run `py -3.12 run.py install` from `backend`. If the launcher is unavailable, use the full path to a supported native interpreter, for example `& 'C:\path\to\python.exe' run.py install`.
  Docker Desktop needs the WSL 2 backend. CI builds on Windows too, so if something breaks only on Windows you can feel free to open an issue.
- **macOS:** `python3` may be the only command available. Docker Desktop or Colima both work.
- **Linux:** add your user to the `docker` group, or every Docker command will need `sudo`.

## Which LLM should I use?
The backend needs a large language model. Pick whatever best fits your machine:
- **No GPU support:** use a hosted provider. `backend/.env.example` is already set up for [Groq](https://console.groq.com/), so obtain an API key and configure it as described below. Also set `ENABLE_RERANKING="False"` in `backend/.env` unless you configure your own reranker; the example points to a private service that the local Docker setup does not start.
 - **If I want everything local:** install and start [Ollama](https://ollama.com/), then run `ollama pull <model>` for a model that supports tool calling. In `backend/.env`, set both `ROUTER_LLM_PROVIDER` and `FINAL_LLM_PROVIDER` to `"ollama"`, both corresponding `*_LLM_MODEL_NAME` values to the pulled model's name, and both `*_LLM_BASE_URL` values to `"http://localhost:11434/"`. Set `ENABLE_RERANKING="False"` unless you configure your own reranker. Ollama is slower on CPU, and bigger models need a lot of RAM.

## Run Locally

You need two processes running at the same time: the Python backend and Jenkins with the plugin.

### IDE configuration

See [IDE configuration](https://www.jenkins.io/doc/developer/development-environment/ide-configuration/).

### Backend

Copy `backend/.env.example` to `backend/.env`, then set `JWT_SECRET_KEY` and the API keys for your LLM provider. Correct the example's quoting by setting `ALLOW_ORIGINS='["http://localhost:5173", "http://localhost:5172"]'` before starting the backend. If you use pyenv and don't have 3.14 installed, run `pyenv shell 3.12` (or 3.13) first, because `backend/.python-version` asks for 3.14. After that:

```
cd backend
```
```
python run.py install
```
```
python run.py dev
```

`dev` starts Postgres and Qdrant in Docker, then serves the API at `http://127.0.0.1:8000` and reloads it when you change code.

### CLI

In a second terminal, from the repository root:

```
mvn hpi:run
```

```
...
INFO: Jenkins is fully up and running
```

Open http://localhost:8080/jenkins/ and go to **Manage Jenkins > System > AI Chatbot Settings**.\
Set the backend URL to `http://127.0.0.1:8000/`. Create a Jenkins **Secret text** credential whose secret matches `JWT_SECRET_KEY` in `backend/.env`, then select that credential in **API Key Credential** and save the configuration.

Maven builds the frontend for you. It downloads its own Node 22.14.0 into `frontend/node`, runs `npm install` and `npm run build`, and the build output goes to `src/main/webapp`. You don't need Node installed for this step.

The vector database starts empty. To load the Jenkins docs, see [Configuration](https://jenkinsci.github.io/user-guide-ai-chatbot-plugin/user-guide/configuration.html).

### Building frontend code

For UI work you can skip Jenkins and run the Vite dev server straight against the backend. Keep the backend running, then create `frontend/.env.local`:

```
VITE_DEV_API_URL=http://127.0.0.1:8000/
VITE_DUMMY_JWT_KEY=<token>
```

The token has to be signed with your `JWT_SECRET_KEY`. Generate one from the `backend` folder:

```
# Windows
.venv\Scripts\python -c "from jose import jwt; print(jwt.encode({'sub': 'dev-user'}, 'YOUR_JWT_SECRET_KEY', algorithm='HS256'))"

# macOS / Linux
.venv/bin/python -c "from jose import jwt; print(jwt.encode({'sub': 'dev-user'}, 'YOUR_JWT_SECRET_KEY', algorithm='HS256'))"
```

Then start the dev server:

```
cd ../frontend
```
```
npm install
```
```
npm run dev
```

It runs at http://localhost:5173, which the backend already accepts through `ALLOW_ORIGINS` in `.env.example`.

### Build and package

To build the `.hpi` and run the Java and frontend tests:

```
mvn package
```

For a quicker build without the tests:

```
mvn package -P quick-build
```

### Running tests

Java and frontend:

```
mvn test
```

Frontend only:

```
cd frontend
```
```
npm test
```

Backend:

```
cd backend
```
```
python run.py test
```

## Tips for contributing in this repo

- Try the plugin as a user first. Anything that confuses you or breaks along the way is a good first issue: a bug, a missing feature or an outdated doc.
- Open an issue before the PR and wait until a maintainer agrees with the enhancement or the bug and your approach. Agreeing on the approach first saves a round of rework later.
- An issue can need more than one PR: for a big chnage, split it into [stacked pull requests](https://docs.github.com/en/pull-requests/how-tos/stacked-pull-requests), a chain of smaller PRs that build on each other and are reviewed and merged in order.
- If a library does what you need, use it instead of writing your own parser.
- Add tests in the same PR as the changes:
  - frontend: Vitest, in `frontend/src/tests/`
  - Java: JUnit with `@WithJenkins`, in `src/test/java/`
  - backend: pytest, in `backend/tests/`
- Reviews can take time so be patient. If you have heard nothing after a week, a short, polite ping on the PR is fine. Usually you'll get a review sooner.

## License

Licensed under MIT, see [LICENSE](LICENSE.md).