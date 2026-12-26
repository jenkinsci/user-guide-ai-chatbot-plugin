from agent.utils import remove_chunk_overlap


def test_overlap_is_removed_from_long_chunks():
    shared = "Restart Jenkins after you change this setting. "
    first = "The controller schedules builds and sends them to agents. " * 4 + shared
    second = shared + "Then open the build log and check the agent. " * 4

    result = remove_chunk_overlap([first, second])

    assert result == first + second[len(shared) :]


def test_overlap_is_removed_when_a_longer_phrase_repeats_elsewhere():
    first = "Run the Jenkins controller first. Then restart it"
    second = "restart it. Run the Jenkins controller again."

    result = remove_chunk_overlap([first, second])

    assert result == (
        "Run the Jenkins controller first. "
        "Then restart it. Run the Jenkins controller again."
    )


def test_single_matching_letter_is_not_treated_as_overlap():
    result = remove_chunk_overlap(["Connect the agents", "start the build"])

    assert result == "Connect the agentsstart the build"
