"""What the data pipeline should produce from mock_collector_output_data.py."""

from data.models import DataSource

EXPECTED_DOCUMENTS = {
    DataSource.JENKINS_DOCS: {
        "J_DOC": {
            "data_source": "jenkins_docs",
            "title": "Jenkins User Documentation",
            "path": "doc/",
            "type": "non_developer",
            "version": "2.567",
        },
        "J_DOC-BOOK-GETTING-STARTED": {
            "data_source": "jenkins_docs",
            "title": "User Handbook Overview",
            "path": "doc/book/getting-started/",
            "type": "non_developer",
            "version": "2.567",
        },
        "J_DOC-BOOK-INSTALLING": {
            "data_source": "jenkins_docs",
            "title": "Installing Jenkins",
            "path": "doc/book/installing/",
            "type": "non_developer",
            "version": "2.567",
        },
    },
    DataSource.PLUGIN_DOCS: {
        "P_APPCIRCLE-ENTERPRISE-STORE": {
            "data_source": "plugin_docs",
            "plugin_name": "appcircle-enterprise-store",
            "version": "1.8",
        },
        "P_APPCIRCLE-TESTING-DISTRIBUTION": {
            "data_source": "plugin_docs",
            "plugin_name": "appcircle-testing-distribution",
            "version": "1.10",
        },
        "P_APPDOME-BUILD-2SECURE": {
            "data_source": "plugin_docs",
            "plugin_name": "appdome-build-2secure",
            "version": "1.3.1",
        },
    },
    DataSource.DISCOURSE_TOPICS: {
        "D_16858": {
            "data_source": "discourse_topics",
            "topic_id": "7329",
            "answer_id": "16858",
            "title": 'Jenkins stuck on "Please wait while Jenkins is getting ready to work" page during installation on Windows',
            "url": "/t/jenkins-stuck-on-please-wait-while-jenkins-is-getting-ready-to-work-page-during-installation-on-windows/7329/13",
            "is_solution": True,
            "created_at": "2023-06-08T19:15:33.981Z",
        },
        "D_55389": {
            "data_source": "discourse_topics",
            "topic_id": "36799",
            "answer_id": "55389",
            "title": "Jenkins console output with Ansi color plugin bug",
            "url": "/t/jenkins-console-output-with-ansi-color-plugin-bug/36799/5",
            "is_solution": True,
            "created_at": "2026-05-04T09:10:15.674Z",
        },
        "D_55651": {
            "data_source": "discourse_topics",
            "topic_id": "37029",
            "answer_id": "55651",
            "title": "Unable to setup Jenkins in Amazon EC2 instance",
            "url": "/t/unable-to-setup-jenkins-in-amazon-ec2-instance/37029/2",
            "is_solution": False,
            "created_at": "2026-05-26T20:38:57.908Z",
        },
    },
    DataSource.REDDIT_THREADS: {
        "R_IQA23R5": {
            "data_source": "reddit_threads",
            "post_id": "t3_xqlayx",
            "reply_id": "t1_iqa23r5",
            "title": "Git permission denied on Jenkins for default SYSTEM user. How do I generate the SSH pub/private key for SYSTEM user?",
            "upvotes": 2,
            "created_at": "2022-09-28T20:05:21+00:00",
        },
        "R_JND54GH": {
            "data_source": "reddit_threads",
            "post_id": "t3_143ltcv",
            "reply_id": "t1_jnd54gh",
            "title": "Trying to build docker image using jenkins getting strange error, please help me.",
            "upvotes": 2,
            "created_at": "2023-06-08T06:59:53+00:00",
        },
    },
}

EXPECTED_CHUNKS = {
    DataSource.JENKINS_DOCS: {
        "J_DOC": 5,
        "J_DOC-BOOK-GETTING-STARTED": 2,
        "J_DOC-BOOK-INSTALLING": 2,
    },
    DataSource.PLUGIN_DOCS: {
        "P_APPCIRCLE-ENTERPRISE-STORE": 9,
        "P_APPCIRCLE-TESTING-DISTRIBUTION": 16,
        "P_APPDOME-BUILD-2SECURE": 3,
    },
    DataSource.DISCOURSE_TOPICS: {
        "D_16858": 2,
        "D_55389": 3,
        "D_55651": 2,
    },
    DataSource.REDDIT_THREADS: {
        "R_IQA23R5": 4,
        "R_JND54GH": 13,
    },
}

EXPECTED_CODE_BLOCKS = {
    DataSource.JENKINS_DOCS: {
        "CB_J_DOC_N_0": 1,
    },
    DataSource.PLUGIN_DOCS: {
        "CB_P_APPCIRCLE-ENTERPRISE-STORE_N_0": 1,
        "CB_P_APPCIRCLE-TESTING-DISTRIBUTION_N_0": 1,
    },
    DataSource.DISCOURSE_TOPICS: {
        "CB_D_55389_N_0": 1,
    },
    DataSource.REDDIT_THREADS: {
        "CB_R_JND54GH_N_0": 42,
        "CB_R_JND54GH_N_1": 1,
        "CB_R_JND54GH_N_2": 4,
    },
}
