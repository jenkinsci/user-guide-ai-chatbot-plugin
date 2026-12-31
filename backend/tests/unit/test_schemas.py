from schemas import UploadContext


def test_failed_tests_reach_the_stored_context():
    payload = {
        "jenkinsContext": {
            "buildDetails": {
                "number": 2,
                "testResults": {
                    "total": 3,
                    "failed": 1,
                    "skipped": 0,
                    "failedTests": [
                        {
                            "name": "AppTest.testDivide",
                            "errorDetails": "expected 2 but was 3",
                            "stackTrace": "java.lang.AssertionError",
                            "age": 1,
                        }
                    ],
                },
            }
        }
    }

    context = UploadContext.model_validate(payload).jenkins_context
    stored = context.model_dump(exclude_none=True)

    assert stored["build_details"]["test_results"]["failed_tests"] == [
        {
            "name": "AppTest.testDivide",
            "error_details": "expected 2 but was 3",
            "stack_trace": "java.lang.AssertionError",
            "age": 1,
        }
    ]
