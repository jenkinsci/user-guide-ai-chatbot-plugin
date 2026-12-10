# Quick Installation

This guide explains how to quickly set up the plugin to try it for the first time, skipping additional configurations (not suitable for production).

### 1. Prerequisites

Before you begin, ensure you have the following installed on your system:
* **Git**
* **Python**: 3.12+
* **Docker**

### 2. Install the plugin on the Jenkins instance

Go in Manage Jenkins > Plugins > Available Plugins, search for "AI Chatbot to Guide User Workflow". Select it and click the button "Install". 

### 3. Clone the Repository

Open your terminal, navigate to the folder where you want to save the project, and run the following command:

```bash
git clone https://github.com/jenkinsci/user-guide-ai-chatbot-plugin
```

### 4. Navigate to the Project Directory

Change your current working directory to the newly cloned project folder:

```bash
cd user-guide-ai-chatbot-plugin
```

### 5. Configure environment file

Create a copy of the .env.prod.example file in the backend folder and name it .env.prod
Change the following vars:

```bash
########### JENKINS ############
JENKINS_URL="http://host.docker.internal:8080" # Url of the jenkins instance, as seen from the backend container
JWT_SECRET_KEY="your-secret-key" # openssl rand -hex 32

########### AGENT ############
ROUTER_LLM_PROVIDER="groq"
ROUTER_LLM_MODEL_NAME = "openai/gpt-oss-20b"
ROUTER_LLM_BASE_URL = "https://api.groq.com/openai/v1/"
ROUTER_LLM_API_KEY = "your-secret-key"

FINAL_LLM_PROVIDER="groq"
FINAL_LLM_MODEL_NAME = "openai/gpt-oss-20b"
FINAL_LLM_BASE_URL = "https://api.groq.com/openai/v1/"
FINAL_LLM_API_KEY = "your-secret-key"

########### RERANKER ############
ENABLE_RERANKING="False"

# ... rest unchanged
```

The backend runs in Docker, so `localhost` there is the backend container and not your machine. `host.docker.internal` points to the machine running Docker. If you start Jenkins with `mvn hpi:run`, add `/jenkins` at the end of the URL.

Reranking is on in the example file and points to a reranker server that won't exist on your network, so every docs search waits about 75 seconds before giving up on it. Keep it off unless you run one, see [Configuration](configuration.md).

### 6. Setup in Jenkins

Go in Manage Jenkins > System, scroll until you find the section "AI Chatbot Settings".

Set the following vars: 

**Backend URL** -> has to be the url of the FastAPI backend server, if hosted on the same machine set "http://127.0.0.1:8000/". If Jenkins itself runs in a Docker container, use "http://host.docker.internal:8000/" instead (on Linux, start the Jenkins container with `--add-host=host.docker.internal:host-gateway`).

**API Key Credential** -> click **Add**, choose **Secret text** and paste the value of `JWT_SECRET_KEY` as the secret. Then pick the new credential in the dropdown, it isn't selected automatically.


### 7. Run the project

Execute the following command: 

```bash
cd backend
python run.py prod
```

### 8. Load the Jenkins docs

The vector db starts empty, so until you load some data the chatbot answers without the Jenkins documentation. With the backend running, execute:

```bash
docker exec fastapi_backend python -m data.manager --sources jenkins_docs
```

This takes a while (20 to 45 minutes on a laptop), let it finish before using the chatbot. To load other sources like plugin docs or Discourse topics, see [Configuration](configuration.md).

### 9. Open the chatbot

Go back to Jenkins, you should be able to see the button to open chatbot panel at the bottom right of the screen. If it isn't there, restart Jenkins.

![Open panel button](../../_static/images/ai-chatbot-button.png)


