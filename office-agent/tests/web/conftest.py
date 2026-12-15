"""Temporary full-suite check for #1378. Remove before requesting review."""

import pytest


@pytest.fixture(params=range(30))
def investigation_iteration(request: pytest.FixtureRequest) -> int:
    return request.param
