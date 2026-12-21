package io.jenkins.plugins.chatbot;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.auth0.jwt.JWT;
import com.auth0.jwt.algorithms.Algorithm;
import com.cloudbees.plugins.credentials.Credentials;
import com.cloudbees.plugins.credentials.CredentialsParameterDefinition;
import com.cloudbees.plugins.credentials.CredentialsParameterValue;
import com.cloudbees.plugins.credentials.CredentialsProvider;
import com.cloudbees.plugins.credentials.CredentialsScope;
import com.cloudbees.plugins.credentials.SystemCredentialsProvider;
import com.cloudbees.plugins.credentials.common.StandardCredentials;
import com.cloudbees.plugins.credentials.common.StandardUsernamePasswordCredentials;
import com.cloudbees.plugins.credentials.domains.Domain;
import com.cloudbees.plugins.credentials.domains.DomainRequirement;
import com.cloudbees.plugins.credentials.impl.BaseStandardCredentials;
import com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl;
import hudson.FilePath;
import hudson.Launcher;
import hudson.model.AbstractBuild;
import hudson.model.BuildListener;
import hudson.model.Cause;
import hudson.model.FreeStyleBuild;
import hudson.model.FreeStyleProject;
import hudson.model.Item;
import hudson.model.ParametersAction;
import hudson.model.ParametersDefinitionProperty;
import hudson.model.PasswordParameterDefinition;
import hudson.model.PasswordParameterValue;
import hudson.model.Result;
import hudson.model.Run;
import hudson.model.User;
import hudson.model.queue.QueueTaskFuture;
import hudson.security.ACL;
import hudson.security.ACLContext;
import hudson.tasks.junit.CaseResult;
import hudson.tasks.junit.JUnitResultArchiver;
import hudson.tasks.junit.TestResultAction;
import hudson.tasks.test.AbstractTestResultAction;
import hudson.util.Secret;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Date;
import java.util.List;
import net.sf.json.JSONArray;
import net.sf.json.JSONObject;
import org.htmlunit.WebResponse;
import org.jenkinsci.plugins.plaincredentials.StringCredentials;
import org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl;
import org.junit.jupiter.api.Test;
import org.jvnet.hudson.test.JenkinsRule;
import org.jvnet.hudson.test.TestBuilder;
import org.jvnet.hudson.test.TestExtension;
import org.jvnet.hudson.test.junit.jupiter.WithJenkins;
import org.springframework.security.core.Authentication;

@WithJenkins
class ChatbotApiActionTest {

    private static final String SECRET = "0123456789qwertyuiop0123456789abcdef";
    private static final String ISSUER = "fastapi-backend";

    @Test
    void rejectsMissingOrBadToken(JenkinsRule j) throws Exception {
        configureSecret();
        Date inOneMinute = new Date(System.currentTimeMillis() + 60_000);
        Date oneMinuteAgo = new Date(System.currentTimeMillis() - 60_000);

        assertEquals(200, statusFor(j, token(SECRET, ISSUER, inOneMinute)));

        assertEquals(401, statusFor(j, null));
        assertEquals(401, statusFor(j, "Basic abc"));
        assertEquals(401, statusFor(j, token("some-other-secret-that-is-32-chars!", ISSUER, inOneMinute)));
        assertEquals(401, statusFor(j, token(SECRET, "jenkins-chatbot-proxy", inOneMinute)));
        assertEquals(401, statusFor(j, token(SECRET, ISSUER, oneMinuteAgo)));
    }

    @Test
    void rejectsUnsafePaths(JenkinsRule j) throws Exception {
        configureSecret();

        for (String path : List.of("../x", "a/../../x", "/etc/passwd", "\\x", "C:\\x")) {
            JSONObject result = readFile(j, "app", 1, "ws-default", path);
            assertEquals("error", result.getString("status"), path);
            assertTrue(result.getString("message").contains("Path traversal is not allowed"), path);
        }

        assertEquals(
                "File path cannot be empty.",
                readFile(j, "app", 1, "ws-default", "").getString("message"));
    }

    @Test
    void readsWorkspaceFile(JenkinsRule j) throws Exception {
        configureSecret();
        buildJobWithWorkspace(j);

        JSONObject result = readFile(j, "app", 1, "ws-default", "src/App.java");

        assertEquals("success", result.getString("status"));
        assertEquals("class App {}", result.getString("content"));
    }

    @Test
    void workspaceTreeSkipsHeavyFolders(JenkinsRule j) throws Exception {
        configureSecret();
        buildJobWithWorkspace(j);

        String tree =
                get(j, "workspaceTree?jobName=app&buildNumber=1", validToken()).getContentAsString();

        assertTrue(tree.contains("App.java"));
        assertFalse(tree.contains(".git"));
        assertFalse(tree.contains("node_modules"));
        assertFalse(tree.contains("target"));
    }

    @Test
    void truncatesLargeFiles(JenkinsRule j) throws Exception {
        configureSecret();
        buildJobWithWorkspace(j);

        String content = readFile(j, "app", 1, "ws-default", "big.txt").getString("content");

        assertTrue(content.endsWith("[FILE TRUNCATED]"));
        assertTrue(content.length() < 60_000);
    }

    @Test
    void unknownJobBuildOrWorkspace(JenkinsRule j) throws Exception {
        configureSecret();
        buildJobWithWorkspace(j);

        assertEquals(
                "Job or Build not found.",
                readFile(j, "missing", 1, "ws-default", "src/App.java").getString("message"));
        assertEquals(
                "Job or Build not found.",
                readFile(j, "app", 99, "ws-default", "src/App.java").getString("message"));
        assertEquals(
                "Invalid or missing Workspace ID.",
                readFile(j, "app", 1, "wrong-id", "src/App.java").getString("message"));
    }

    @Test
    void failedTestsCarryTheirAge(JenkinsRule j) throws Exception {
        FreeStyleProject project = junitProject(j, build -> {
            String cases = failingCase("testOld", "old trace");
            return build.getNumber() == 1 ? cases : cases + failingCase("testNew", "new trace");
        });
        j.buildAndAssertStatus(Result.UNSTABLE, project);
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        JSONArray failedTests = testResults(j, build).getJSONArray("failedTests");

        assertEquals(2, failedTests.size());
        assertFailedTest(failedTests.getJSONObject(0), "AppTest.testNew", 1, "new trace");
        assertFailedTest(failedTests.getJSONObject(1), "AppTest.testOld", 2, "old trace");
    }

    @Test
    void capsFailedTests(JenkinsRule j) throws Exception {
        FreeStyleProject project = junitProject(j, build -> {
            StringBuilder cases = new StringBuilder();
            for (int i = 0; i < 12; i++) {
                cases.append(failingCase("test" + i, "x".repeat(3000)));
            }
            return cases.toString();
        });
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        JSONObject tests = testResults(j, build);
        JSONArray failedTests = tests.getJSONArray("failedTests");

        assertEquals(12, tests.getInt("failed"));
        assertEquals(10, failedTests.size());
        int details = 0;
        for (int i = 0; i < failedTests.size(); i++) {
            JSONObject failedTest = failedTests.getJSONObject(i);
            assertTrue(failedTest.getString("name").startsWith("AppTest.test"));
            assertEquals(1, failedTest.getInt("age"));
            details += failedTest.optString("errorDetails").length();
            details += failedTest.optString("stackTrace").length();
        }
        assertTrue(failedTests.getJSONObject(0).getString("stackTrace").endsWith("[CONTENT TRUNCATED]"));
        assertFalse(failedTests.getJSONObject(9).has("stackTrace"));
        // The last trace can go over by the truncation marker
        assertTrue(details <= 4000 + "... [CONTENT TRUNCATED]".length(), "details: " + details);
    }

    @Test
    void capsLongTestNames(JenkinsRule j) throws Exception {
        String name = "testCase[" + "y".repeat(5000) + "]";
        FreeStyleProject project = junitProject(j, build -> failingCase(name, "trace"));
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        JSONObject failedTest =
                testResults(j, build).getJSONArray("failedTests").getJSONObject(0);

        assertEquals(("AppTest." + name).substring(0, 300) + "... [CONTENT TRUNCATED]", failedTest.getString("name"));
    }

    @Test
    void masksSecretsInFailedTests(JenkinsRule j) throws Exception {
        List<StandardCredentials> used = List.of(
                new StringCredentialsImpl(
                        CredentialsScope.GLOBAL, "api-token", "API token", Secret.fromString("tok-123456")),
                new UsernamePasswordCredentialsImpl(CredentialsScope.GLOBAL, "db", "DB", "admin", "db-pass-987"),
                // Too short to mask, it would hide "test" all over the trace
                new UsernamePasswordCredentialsImpl(CredentialsScope.GLOBAL, "dev", "Dev", "dev", "test"),
                // A blank placeholder would hide the indent of the trace
                new StringCredentialsImpl(CredentialsScope.GLOBAL, "blank", "Blank", Secret.fromString("        ")),
                // A provider that can't resolve its secret must not drop the context
                new UnavailableCredentials(),
                // Read from a file, with a trailing newline the test output doesn't have
                new StringCredentialsImpl(
                        CredentialsScope.GLOBAL, "file-token", "File token", Secret.fromString("nl-secret-42\n")));
        SystemCredentialsProvider.getInstance().getCredentials().addAll(used);
        // The build never binds it, so its secret must not be read
        SystemCredentialsProvider.getInstance().getCredentials().add(new UnusedCredentials());
        FreeStyleProject project = junitProject(j, build -> {
            // What a credentials binding records when the build uses them
            CredentialsProvider.trackAll(build, used);
            return "<testcase classname=\"AppTest\" name=\"testLogin[tok-123456]\">"
                    + "<failure message=\"401 for tok-123456 and nl-secret-42\">"
                    + "AssertionError: db-pass-987 rejected, pin 4821 too\n        at AppTest.testLogin"
                    + "</failure></testcase>";
        });
        project.addProperty(new ParametersDefinitionProperty(new PasswordParameterDefinition("PASS", "", "")));
        FreeStyleBuild build = j.assertBuildStatus(
                Result.UNSTABLE,
                project.scheduleBuild2(0, new ParametersAction(new PasswordParameterValue("PASS", "4821"))));

        JSONObject failedTest =
                testResults(j, build).getJSONArray("failedTests").getJSONObject(0);

        assertEquals("AppTest.testLogin[****]", failedTest.getString("name"));
        assertEquals("401 for **** and ****", failedTest.getString("errorDetails"));
        assertEquals(
                "AssertionError: **** rejected, pin **** too\n        at AppTest.testLogin",
                failedTest.getString("stackTrace"));
    }

    @Test
    void masksUsernamesMarkedSecret(JenkinsRule j) throws Exception {
        UsernamePasswordCredentialsImpl secretUser = new UsernamePasswordCredentialsImpl(
                CredentialsScope.GLOBAL, "svc", "Svc", "svc-user-31", "svc-pass-31");
        secretUser.setUsernameSecret(true);
        UsernamePasswordCredentialsImpl plainUser =
                new UsernamePasswordCredentialsImpl(CredentialsScope.GLOBAL, "ci", "CI", "ci-builder", "ci-pass-32");
        List<StandardCredentials> used = List.of(secretUser, plainUser);
        SystemCredentialsProvider.getInstance().getCredentials().addAll(used);
        FreeStyleProject project = junitProject(j, build -> {
            CredentialsProvider.trackAll(build, used);
            return failingCase("testLogin", "svc-user-31 and ci-builder rejected");
        });
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        assertEquals(
                "**** and ci-builder rejected",
                testResults(j, build)
                        .getJSONArray("failedTests")
                        .getJSONObject(0)
                        .getString("stackTrace"));
    }

    @Test
    void masksSecretUsernameWhenPasswordIsUnavailable(JenkinsRule j) throws Exception {
        VaultUser user = new VaultUser();
        SystemCredentialsProvider.getInstance().getCredentials().add(user);
        FreeStyleProject project = junitProject(j, build -> {
            CredentialsProvider.track(build, user);
            return failingCase("testLogin", "vault-user-41 rejected");
        });
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        assertEquals(
                "**** rejected",
                testResults(j, build)
                        .getJSONArray("failedTests")
                        .getJSONObject(0)
                        .getString("stackTrace"));
    }

    private static class VaultUser extends BaseStandardCredentials implements StandardUsernamePasswordCredentials {
        VaultUser() {
            super(CredentialsScope.GLOBAL, "vault-user", "Vault user");
        }

        @Override
        public String getUsername() {
            return "vault-user-41";
        }

        @Override
        public boolean isUsernameSecret() {
            return true;
        }

        @Override
        public Secret getPassword() {
            throw new IllegalStateException("vault is down");
        }
    }

    @Test
    void masksTheTokenTheBuildGot(JenkinsRule j) throws Exception {
        PerBuildToken token = new PerBuildToken();
        SystemCredentialsProvider.getInstance().getCredentials().add(token);
        FreeStyleProject project = junitProject(j, build -> {
            CredentialsProvider.track(build, token);
            return failingCase("testPush", "sent build-token-22, stored item-token-11");
        });
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        assertEquals(
                "sent ****, stored ****",
                testResults(j, build)
                        .getJSONArray("failedTests")
                        .getJSONObject(0)
                        .getString("stackTrace"));
    }

    // Like a GitHub App credential, each build gets its own token
    private static class PerBuildToken extends BaseStandardCredentials implements StringCredentials {
        PerBuildToken() {
            super(CredentialsScope.GLOBAL, "app", "App");
        }

        @Override
        public Secret getSecret() {
            return Secret.fromString("item-token-11");
        }

        @Override
        public Credentials forRun(Run<?, ?> context) {
            return new StringCredentialsImpl(
                    CredentialsScope.GLOBAL, "app", "App", Secret.fromString("build-token-22"));
        }
    }

    @Test
    void masksUntrackedCredentialsOnlyWhenTrackingIsOff(JenkinsRule j) throws Exception {
        SystemCredentialsProvider.getInstance()
                .getCredentials()
                .add(new StringCredentialsImpl(
                        CredentialsScope.GLOBAL, "untracked", "Untracked", Secret.fromString("untracked-77")));
        FreeStyleProject project = junitProject(j, build -> failingCase("testCall", "sent untracked-77"));
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        assertEquals(
                "sent untracked-77",
                testResults(j, build)
                        .getJSONArray("failedTests")
                        .getJSONObject(0)
                        .getString("stackTrace"));
        // Without tracking there's no record of use, so every visible credential is masked
        System.setProperty("CredentialsProvider.fingerprintEnabled", "false");
        try {
            assertEquals(
                    "sent ****",
                    testResults(j, build)
                            .getJSONArray("failedTests")
                            .getJSONObject(0)
                            .getString("stackTrace"));
        } finally {
            System.clearProperty("CredentialsProvider.fingerprintEnabled");
        }
    }

    @Test
    void masksCredentialsUsedWhereAggregatedTestsRan(JenkinsRule j) throws Exception {
        StringCredentialsImpl token = new StringCredentialsImpl(
                CredentialsScope.GLOBAL, "child-token", "Child token", Secret.fromString("child-secret-1"));
        SystemCredentialsProvider.getInstance().getCredentials().add(token);
        FreeStyleProject child = junitProject(j, build -> {
            CredentialsProvider.track(build, token);
            return failingCase("testCall", "sent child-secret-1 with pin 7391");
        });
        child.addProperty(new ParametersDefinitionProperty(new PasswordParameterDefinition("PIN", "", "")));
        FreeStyleBuild childBuild = j.assertBuildStatus(
                Result.UNSTABLE,
                child.scheduleBuild2(0, new ParametersAction(new PasswordParameterValue("PIN", "7391"))));
        // Like a matrix build, the parent only aggregates tests that ran in another build
        FreeStyleBuild parentBuild = j.buildAndAssertSuccess(j.createFreeStyleProject("parent"));
        parentBuild.addAction(new AggregatedResults(
                childBuild.getAction(TestResultAction.class).getFailedTests()));

        // The child's own password parameter is masked too
        assertEquals(
                "sent **** with pin ****",
                testResults(j, parentBuild)
                        .getJSONArray("failedTests")
                        .getJSONObject(0)
                        .getString("stackTrace"));
    }

    @Test
    void masksCredentialsOnlyTheAggregatedJobCanSee(JenkinsRule j) throws Exception {
        FreeStyleProject child = junitProject(j, build -> {
            CredentialsProvider.track(build, ChildOnlyProvider.TOKEN);
            return failingCase("testCall", "sent child-only-secret-2");
        });
        FreeStyleBuild childBuild = j.buildAndAssertStatus(Result.UNSTABLE, child);
        FreeStyleBuild parentBuild = j.buildAndAssertSuccess(j.createFreeStyleProject("parent"));
        parentBuild.addAction(new AggregatedResults(
                childBuild.getAction(TestResultAction.class).getFailedTests()));

        assertEquals(
                "sent ****",
                testResults(j, parentBuild)
                        .getJSONArray("failedTests")
                        .getJSONObject(0)
                        .getString("stackTrace"));
    }

    // Like a folder store, it only shows its credential to the child job
    @TestExtension("masksCredentialsOnlyTheAggregatedJobCanSee")
    public static class ChildOnlyProvider extends CredentialsProvider {
        static final StringCredentialsImpl TOKEN = new StringCredentialsImpl(
                CredentialsScope.GLOBAL, "child-only", "Child only", Secret.fromString("child-only-secret-2"));

        @Override
        public <C extends Credentials> List<C> getCredentialsInItem(
                Class<C> type, Item item, Authentication authentication, List<DomainRequirement> domainRequirements) {
            if ("tests".equals(item.getFullName()) && type.isInstance(TOKEN)) {
                return List.of(type.cast(TOKEN));
            }
            return List.of();
        }
    }

    @Test
    void keepsTestResultsWhenCredentialsCannotBeListed(JenkinsRule j) throws Exception {
        StringCredentialsImpl token = new StringCredentialsImpl(
                CredentialsScope.GLOBAL, "ok-token", "OK token", Secret.fromString("ok-secret-55"));
        SystemCredentialsProvider.getInstance().getCredentials().add(token);
        FreeStyleProject project = junitProject(j, build -> {
            CredentialsProvider.track(build, token);
            return failingCase("testBroken", "some trace with ok-secret-55");
        });
        FreeStyleBuild build = j.buildAndAssertStatus(Result.UNSTABLE, project);

        JSONObject failedTest =
                testResults(j, build).getJSONArray("failedTests").getJSONObject(0);

        assertEquals("AppTest.testBroken", failedTest.getString("name"));
        // The broken provider doesn't stop the working one from being masked
        assertEquals("some trace with ****", failedTest.getString("stackTrace"));
    }

    @TestExtension("keepsTestResultsWhenCredentialsCannotBeListed")
    public static class UnreachableProvider extends CredentialsProvider {
        @Override
        public <C extends Credentials> List<C> getCredentialsInItem(
                Class<C> type, Item item, Authentication authentication, List<DomainRequirement> domainRequirements) {
            throw new IllegalStateException("credentials backend is down");
        }
    }

    @Test
    void masksUserCredentialsFromCredentialsParameter(JenkinsRule j) throws Exception {
        j.jenkins.setSecurityRealm(j.createDummySecurityRealm());
        User alice = User.getById("alice", true);
        try (ACLContext ignored = ACL.as2(alice.impersonate2())) {
            CredentialsProvider.lookupStores(alice)
                    .iterator()
                    .next()
                    .addCredentials(
                            Domain.global(),
                            new StringCredentialsImpl(
                                    CredentialsScope.USER,
                                    "alice-token",
                                    "Alice",
                                    Secret.fromString("alice-secret-77")));
        }
        FreeStyleProject project = junitProject(
                j,
                build -> "<testcase classname=\"AppTest\" name=\"testDeploy\">"
                        + "<failure message=\"denied for alice-secret-77\">trace</failure></testcase>");
        project.addProperty(new ParametersDefinitionProperty(
                new CredentialsParameterDefinition("CRED", "", "", StringCredentials.class.getName(), false)));
        // Queued by alice, as when she picks her own credential in the UI
        QueueTaskFuture<FreeStyleBuild> future;
        try (ACLContext ignored = ACL.as2(alice.impersonate2())) {
            future = project.scheduleBuild2(
                    0,
                    new Cause.UserIdCause("alice"),
                    new ParametersAction(new CredentialsParameterValue("CRED", "alice-token", "")));
        }
        FreeStyleBuild build = j.assertBuildStatus(Result.UNSTABLE, future);

        JSONObject failedTest =
                testResults(j, build).getJSONArray("failedTests").getJSONObject(0);

        assertEquals("denied for ****", failedTest.getString("errorDetails"));
    }

    private static class UnavailableCredentials extends BaseStandardCredentials implements StringCredentials {
        UnavailableCredentials() {
            super(CredentialsScope.GLOBAL, "vault", "Vault");
        }

        @Override
        public Secret getSecret() {
            throw new IllegalStateException("vault is down");
        }
    }

    // Reading it throws an Error the masking code doesn't catch, so the test fails
    private static class UnusedCredentials extends BaseStandardCredentials implements StringCredentials {
        UnusedCredentials() {
            super(CredentialsScope.GLOBAL, "unused", "Unused");
        }

        @Override
        public Secret getSecret() {
            throw new AssertionError("read the secret of a credential the build didn't use");
        }
    }

    private static class AggregatedResults extends AbstractTestResultAction<AggregatedResults> {
        private final List<CaseResult> failed;

        AggregatedResults(List<CaseResult> failed) {
            this.failed = failed;
        }

        @Override
        public int getFailCount() {
            return failed.size();
        }

        @Override
        public int getTotalCount() {
            return failed.size();
        }

        @Override
        public Object getResult() {
            return failed;
        }

        @Override
        public List<CaseResult> getFailedTests() {
            return failed;
        }
    }

    private interface Report {
        String cases(AbstractBuild<?, ?> build);
    }

    private static FreeStyleProject junitProject(JenkinsRule j, Report report) throws Exception {
        FreeStyleProject project = j.createFreeStyleProject("tests");
        project.getBuildersList().add(new TestBuilder() {
            @Override
            public boolean perform(AbstractBuild<?, ?> build, Launcher launcher, BuildListener listener)
                    throws InterruptedException, java.io.IOException {
                build.getWorkspace()
                        .child("report.xml")
                        .write("<testsuite name=\"AppTest\">" + report.cases(build) + "</testsuite>", "UTF-8");
                return true;
            }
        });
        project.getPublishersList().add(new JUnitResultArchiver("report.xml"));
        return project;
    }

    private static JSONObject testResults(JenkinsRule j, FreeStyleBuild build) throws Exception {
        JSONObject root = new JSONObject();
        j.jenkins.getExtensionList(ChatbotApiAction.class).get(0).addBuildContext(root, build);
        return root.getJSONObject("buildDetails").getJSONObject("testResults");
    }

    private static String failingCase(String name, String trace) {
        return "<testcase classname=\"AppTest\" name=\"" + name + "\"><failure message=\"boom " + name + "\">" + trace
                + "</failure></testcase>";
    }

    private static void assertFailedTest(JSONObject failedTest, String name, int age, String trace) {
        assertEquals(name, failedTest.getString("name"));
        assertEquals(age, failedTest.getInt("age"));
        assertEquals("boom " + name.substring("AppTest.".length()), failedTest.getString("errorDetails"));
        assertEquals(trace, failedTest.getString("stackTrace"));
    }

    private static void configureSecret() {
        SystemCredentialsProvider.getInstance()
                .getCredentials()
                .add(new StringCredentialsImpl(
                        CredentialsScope.GLOBAL, "jwt-secret", "JWT secret", Secret.fromString(SECRET)));
        ChatbotGlobalConfig.get().setJwtSecretId("jwt-secret");
    }

    // A freestyle job "app" whose build #1 writes a few files into its workspace
    private static void buildJobWithWorkspace(JenkinsRule j) throws Exception {
        FreeStyleProject project = j.createFreeStyleProject("app");
        project.getBuildersList().add(new TestBuilder() {
            @Override
            public boolean perform(AbstractBuild<?, ?> build, Launcher launcher, BuildListener listener)
                    throws InterruptedException, java.io.IOException {
                FilePath workspace = build.getWorkspace();
                workspace.child("src/App.java").write("class App {}", "UTF-8");
                workspace.child("big.txt").write("a".repeat(60_000), "UTF-8");
                workspace.child("node_modules/lib.js").write("x", "UTF-8");
                workspace.child(".git/HEAD").write("x", "UTF-8");
                workspace.child("target/App.class").write("x", "UTF-8");
                return true;
            }
        });
        j.buildAndAssertSuccess(project);
    }

    private static String token(String secret, String issuer, Date expiresAt) {
        return "Bearer "
                + JWT.create().withIssuer(issuer).withExpiresAt(expiresAt).sign(Algorithm.HMAC256(secret));
    }

    private static String validToken() {
        return token(SECRET, ISSUER, new Date(System.currentTimeMillis() + 60_000));
    }

    private static JSONObject readFile(JenkinsRule j, String jobName, int buildNumber, String workspaceId, String path)
            throws Exception {
        String query = "workspaceFile?jobName=" + jobName + "&buildNumber=" + buildNumber + "&workspaceId="
                + workspaceId + "&filePath=" + URLEncoder.encode(path, StandardCharsets.UTF_8);
        return JSONObject.fromObject(get(j, query, validToken()).getContentAsString());
    }

    private static int statusFor(JenkinsRule j, String authHeader) throws Exception {
        return get(j, "workspaceTree?jobName=app&buildNumber=1", authHeader).getStatusCode();
    }

    private static WebResponse get(JenkinsRule j, String endpoint, String authHeader) throws Exception {
        JenkinsRule.WebClient webClient = j.createWebClient();
        webClient.getOptions().setJavaScriptEnabled(false);
        webClient.getOptions().setThrowExceptionOnFailingStatusCode(false);
        if (authHeader != null) {
            webClient.addRequestHeader("Authorization", authHeader);
        }
        return webClient.goTo("chatbot-api/" + endpoint, null).getWebResponse();
    }
}
