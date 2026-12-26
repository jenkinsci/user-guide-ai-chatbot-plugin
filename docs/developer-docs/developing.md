# Development Guide

This document explains the commands needed to launch the development environment according to your needs.

## Full-Stack Development (Complete Plugin)
If you want to develop or test the plugin in its entirety, you need to start both the main process and the backend.

1. From the terminal, in the **main (root) folder**, compile and start the base process:
```bash
# Clean the project and run the HPI plugin
mvn install
mvn clean hpi:run
```

2. In a **second terminal**, start the backend in Python. `run.py install` builds the virtualenv with the Python you run it with, so use Python 3.12 to 3.14. If you use pyenv and don't have 3.14 installed, run `pyenv shell 3.12` (or 3.13) first, because `backend/.python-version` asks for 3.14.
```bash
# Navigate to the backend folder and start the dev server
cd backend
python run.py install
python run.py dev
```

## 🎨 Frontend Development (UI Only)
If your work focuses exclusively on improving the user interface, simply start the local frontend server.

```bash
# Navigate to the frontend directory and start the UI dev server
cd frontend
npm install
npm run dev
```

The [frontend README](https://github.com/jenkinsci/user-guide-ai-chatbot-plugin/blob/main/frontend/README.md) lists the other scripts and explains the build.

Before you open a pull request, read [CONTRIBUTING.md](https://github.com/jenkinsci/user-guide-ai-chatbot-plugin/blob/main/CONTRIBUTING.md).