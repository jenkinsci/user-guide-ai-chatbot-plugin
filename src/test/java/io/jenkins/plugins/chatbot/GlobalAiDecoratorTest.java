package io.jenkins.plugins.chatbot;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullAndEmptySource;

class GlobalAiDecoratorTest {

    @ParameterizedTest
    @CsvSource({
        "/, Dashboard",
        "/manage/configure, System Configuration",
        "/manage/, Manage Jenkins",
        "/manage/pluginManager/, Plugin Manager",
        "/job/app/, Job app",
        "/job/app/configure, Configuration Job app",
        "/job/app/12/, Build Job app",
        "/job/app/12/console, Console Job app",
        "/job/team-a/job/app/, Job team-a/app",
        "/job/team-a/job/app/configure, Configuration Job team-a/app",
        "/job/team-a/job/app/12/, Build Job team-a/app",
        "/job/team-a/job/backend/job/app/12/console, Console Job team-a/backend/app",
        "/view/job/job/app/1/, Build Job app",
        "/job/team/job/app/1/artifact/job/report.txt, Build Job team/app",
        "/computer/agent1/, Manage Nodes and Clouds",
        "/view/all/, Generic Page",
    })
    void screenNameFromKnownPages(String path, String expected) {
        GlobalAiDecorator instance = new GlobalAiDecorator();
        assertEquals(expected, instance.getScreenNameFromPath(path));
    }

    @ParameterizedTest
    @NullAndEmptySource
    void unknownPageForMissingPath(String path) {
        GlobalAiDecorator instance = new GlobalAiDecorator();
        assertEquals("Unknown Page", instance.getScreenNameFromPath(path));
    }

    @Test
    void parsesJobNameAndBuildNumber() {
        GlobalAiDecorator instance = new GlobalAiDecorator();
        assertArrayEquals(new String[] {"app", "10"}, instance.getJobNameAndBuildNumber("/job/app/10/"));
        assertArrayEquals(new String[] {"app", null}, instance.getJobNameAndBuildNumber("/job/app/lastBuild/"));
        assertArrayEquals(
                new String[] {"team-a/app", "10"}, instance.getJobNameAndBuildNumber("/job/team-a/job/app/10/"));
        assertArrayEquals(
                new String[] {"team-a/backend/app", null},
                instance.getJobNameAndBuildNumber("/job/team-a/job/backend/job/app/lastBuild/"));
        assertArrayEquals(new String[] {"job/app", "10"}, instance.getJobNameAndBuildNumber("/job/job/job/app/10/"));
        assertArrayEquals(
                new String[] {"team-a/job", "10"}, instance.getJobNameAndBuildNumber("/job/team-a/job/job/10/"));
        assertArrayEquals(
                new String[] {"team-a/app", "10"},
                instance.getJobNameAndBuildNumber("/view/MyView/job/team-a/job/app/10/"));
        assertArrayEquals(new String[] {"app", "1"}, instance.getJobNameAndBuildNumber("/view/job/job/app/1/"));
        assertArrayEquals(
                new String[] {"team/app", "10"}, instance.getJobNameAndBuildNumber("/view/job/job/team/job/app/10/"));
        assertArrayEquals(
                new String[] {"team/app", "1"},
                instance.getJobNameAndBuildNumber("/job/team/job/app/1/artifact/job/report.txt"));
        assertArrayEquals(
                new String[] {"team/app", null},
                instance.getJobNameAndBuildNumber("/job/team/job/app/lastBuild/artifact/job/report.txt"));
        assertArrayEquals(
                new String[] {"team/app", "1"}, instance.getJobNameAndBuildNumber("/job/team/view/job/job/app/1/"));
        assertArrayEquals(new String[] {"view/app", "10"}, instance.getJobNameAndBuildNumber("/job/view/job/app/10/"));
        assertArrayEquals(new String[] {null, null}, instance.getJobNameAndBuildNumber("/view/job/"));
        assertArrayEquals(new String[] {null, null}, instance.getJobNameAndBuildNumber("/job/"));
        assertArrayEquals(new String[] {null, null}, instance.getJobNameAndBuildNumber(null));
        assertArrayEquals(new String[] {null, null}, instance.getJobNameAndBuildNumber("/manage/"));
    }
}
