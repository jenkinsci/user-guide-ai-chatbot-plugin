# Welcome in AI Chatbot to Guide User Workflow Plugin

This is the documentation for the AI ​​Chatbot to Guide User Workflow plugin, which integrates an agent-powered chatbot into the Jenkins interface.
This tool is useful for both beginners who need guidance within the software and experts who need to troubleshoot a specific build failed.

Question: Do you know why the build failed?

![Asking why the build failed](_static/gif/BUILD_FAILED.gif)

Question: How can I install a new plugin?

![Asking how to install a plugin](_static/gif/NEW_PLUGIN.gif)

The documentation is divided into two parts:
- User Guide
- Developer Documentation


The user guides are intended for those who simply want to configure the plugin for an initial overview or those who want to deploy it in production, understanding all the different options and possible configurations.

The developer documentation is intended for developers who want to contribute to the plugin or simply understand its inner workings.

## Where to start

- To try the plugin, follow [Quick Installation](user-guide/quick-installation.md).
- To change the models, databases or tracing, see [Configuration](user-guide/configuration.md).
- To work on the code, read the [Development Guide](developer-docs/developing.md).
- The source code is on [GitHub](https://github.com/jenkinsci/user-guide-ai-chatbot-plugin).

```{toctree}
:maxdepth: 2
:caption: Content:

user-guide/index
developer-docs/index
```