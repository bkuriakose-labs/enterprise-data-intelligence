"""Every reference query runs on the sample, and agrees with its gold semantic query there."""

import pytest

from evaluation.questions import check, load
from tests.integration.conftest import TEST_DSN

pytestmark = pytest.mark.integration


def test_reference_and_semantic_answers_agree_on_the_sample(warehouse):
    expected, problems = check(TEST_DSN, load())
    assert problems == []
    assert len(expected) >= 70
