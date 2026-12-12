# Contributing

**Never report security issues on GitHub, public Jira issues or other public channels (Gitter/Twitter/etc.),
follow the instruction from [Jenkins Security](https://www.jenkins.io/security/#reporting-vulnerabilities) to
report it on [Jenkins Jira](https://issues.jenkins.io/).**

In the Jenkins project we appreciate any kind of contributions: code, documentation, design, etc.
Any contribution counts, and the size does not matter!
Check out [this page](https://jenkins.io/participate/) for more information and links!

There is also a big number of [mailing lists](https://jenkins.io/mailing-lists/) and [chats](https://jenkins.io/chat/).

## Newcomers

If you are a newcomer contributor and have any questions, please do not hesitate to ask in the [Newcomers Gitter channel](https://gitter.im/jenkinsci/newcomer-contributors).

## Useful links

- [Jenkins: Participate and Contribute](https://jenkins.io/participate/)
- [Slides: Contributing to Jenkins - it is all about you](https://docs.google.com/presentation/d/1JHgVzWZAx95IsUAZp8OoyCQGGkrCjzUd7eblwd1Y-hA/edit?usp=sharing)
- [AI Usage Policy for Jenkins Contributions](https://www.jenkins.io/projects/gsoc/ai-usage-policy/)

## Prerequisites
| Tool | Version | Check with |
|---|---|---|
| Java | 21 or 25 | `java -version` |
| Maven | 3.9+ | `mvn -v` |
| Python | 3.12+ (CI uses 3.13) | `python --version` |
| Node.js | 22.x (22.13.0+) or 24.x (only for UI work) | `node -v` |
| Docker | any recent, with Compose | `docker compose version` |

## Notes by Operating System
- **Windows:** use `python`, not `python3`. Docker Desktop needs the WSL 2 backend. CI builds on Windows too, so if something breaks only on Windows you can feel free to open an issue.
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

Copy `backend/.env.example` to `backend/.env`, then set `JWT_SECRET_KEY` and the API keys for your LLM provider. Correct the example's quoting by setting `ALLOW_ORIGINS='["http://localhost:5173", "http://localhost:5172"]'` before starting the backend. After that:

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

## How to contribute effectively
- Try this plugin as a user and then contribute by solving a bug, proposing an enhancement or changing any outdated docs.
- Open an issue first for anything that isn't trivial, discuss with the maintainers and then work accordingly. One issue = One PR
- Ensure you add tests wherever necessary.

## License

Licensed under MIT, see [LICENSE](LICENSE.md).