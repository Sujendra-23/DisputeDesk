"""Keep network/LLM tests opt-in for ordinary offline test runs."""

import os

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Network tests run only when explicitly enabled."""
    for item in items:
        if item.get_closest_marker("llm") and os.environ.get("RUN_LLM_TESTS") != "1":
            item.add_marker(pytest.mark.skip(reason="Set RUN_LLM_TESTS=1 for network/LLM tests"))
        if item.get_closest_marker("postgres") and os.environ.get("RUN_POSTGRES_TESTS") != "1":
            item.add_marker(pytest.mark.skip(reason="Set RUN_POSTGRES_TESTS=1 for Postgres tests"))
