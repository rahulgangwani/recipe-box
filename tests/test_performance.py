"""Response-time budgets. Deselect with: pytest -m "not performance"."""

from statistics import median
from time import perf_counter

import pytest


@pytest.mark.performance
@pytest.mark.parametrize("path, budget_ms", [("/", 100), ("/api/health", 50)])
def test_median_response_time_is_within_budget(client, path, budget_ms):
    timings = []
    for _ in range(20):
        start = perf_counter()
        response = client.get(path)
        response.get_data()
        timings.append((perf_counter() - start) * 1000)
        assert response.status_code == 200
    assert median(timings) < budget_ms
