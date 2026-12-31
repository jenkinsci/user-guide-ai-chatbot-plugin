package io.jenkins.plugins.chatbot;

import hudson.Extension;
import hudson.model.PageDecorator;
import org.kohsuke.stapler.Stapler;
import org.kohsuke.stapler.StaplerRequest2;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

@Extension
public class GlobalAiDecorator extends PageDecorator {

    private static final Logger log = LoggerFactory.getLogger(GlobalAiDecorator.class);

    public GlobalAiDecorator() {
        super();
    }

    /**
     * Entry point for Jelly rendering. Automatically uses the active request path.
     */
    public String getCurrentScreenName() {
        StaplerRequest2 request = Stapler.getCurrentRequest2();
        if (request == null || request.getPathInfo() == null) {
            return "Unknown Page";
        }
        return getScreenNameFromPath(request.getPathInfo());
    }

    /**
     * Determines the readable name of the page the user is currently viewing.
     */
    public String getScreenNameFromPath(String path) {
        if (path == null || path.isEmpty()) {
            return "Unknown Page";
        }

        try {
            // Map common Jenkins URL patterns to readable page names

            // Dashboard / Home
            if (path.equals("/") || path.endsWith("/jenkins/")) {
                return "Dashboard";
            }

            // Manage Jenkins section
            if (path.contains("/manage/")) {
                if (path.endsWith("/manage/configure")) {
                    return "System Configuration";
                } else if (path.endsWith("/manage/pluginManager/")) {
                    return "Plugin Manager";
                }
                return "Manage Jenkins";
            }

            // Job / Pipeline pages
            if (path.contains("/job/")) {
                String[] result = getJobNameAndBuildNumber(path);

                String targetJobName = result[0];
                String buildNumber = result[1];

                if (targetJobName != null) {
                    if (path.endsWith("/configure")) {
                        return "Configuration Job " + targetJobName;
                    } else if (buildNumber != null) {
                        if (path.endsWith("/console")) {
                            return "Console Job " + targetJobName;
                        }
                        return "Build Job " + targetJobName;
                    }
                    return "Job " + targetJobName;
                }
            }

            // Nodes / Executors
            if (path.contains("/computer/")) {
                return "Manage Nodes and Clouds";
            }

            return "Generic Page";

        } catch (Exception e) {
            return "Unknown Page";
        }
    }

    public String[] getJobNameAndBuildNumber(String path) {
        String[] result = new String[2];
        if (path == null || path.isEmpty()) {
            return result;
        }

        String[] segments = path.split("/");
        java.util.List<String> jobParts = new java.util.ArrayList<>();

        int i = 0;
        while (i < segments.length) {
            String segment = segments[i];
            if (segment.isEmpty()) {
                i++;
                continue;
            }

            if ("view".equals(segment)) {
                // Consume /view/<name> so a view named "job" is not treated as a job delimiter.
                i += 2;
                continue;
            }

            if ("job".equals(segment)) {
                if (i + 1 >= segments.length || segments[i + 1].isEmpty()) {
                    break;
                }

                jobParts.add(segments[i + 1]);
                i += 2;

                // Stop parsing once the job hierarchy reaches a build number or non-job page suffix.
                if (i < segments.length && !segments[i].isEmpty()) {
                    String next = segments[i];
                    if (next.matches("\\d+")) {
                        result[1] = next;
                        break;
                    }
                    if (!"job".equals(next) && !"view".equals(next)) {
                        break;
                    }
                }
                continue;
            }

            if (!jobParts.isEmpty()) {
                break;
            }

            i++;
        }

        if (!jobParts.isEmpty()) {
            result[0] = String.join("/", jobParts);
        }

        return result;
    }
}
