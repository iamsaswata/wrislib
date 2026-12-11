from unittest.mock import Mock

import pytest

from wrislib.adapters.engine import _paginate_dataset
from wrislib.core.datasets import get_dataset
from wrislib.exceptions import ApiError

PATH = get_dataset("groundwater").admin_path
DATES = {"startdate": "2024-01-01", "enddate": "2024-01-02"}
A = {"stationCode": "A", "dataTime": "2024-01-01T12:00:00"}
B = dict(A, stationCode="B")
C = dict(A, dataTime="2024-01-02T12:00:00")
LEAK = dict(A, dataTime="2024-01-03T00:00:00")


@pytest.mark.parametrize(
    "left,right",
    [
        ([], []),
        ([A, B], []),
        ([A], [C]),
        ([A, dict(B, stationCode="D")], [C]),
        ([A, dict(B, datatypeCode="MSL")], [C]),
        ([A, dict(B, agencyName="other")], [C]),
        ([A, C], [C]),
    ],
)
def test_split_rejects_lost_observations(left, right):
    client = Mock()
    client.post_dataset.side_effect = [[A, B, C], left, right]
    with pytest.raises(ApiError, match="2024-01-01 to 2024-01-02.*after splitting"):
        _paginate_dataset(client, PATH, DATES, 3)


def test_split_allows_sparse_dates_and_ignores_outside_observations():
    client = Mock()
    client.post_dataset.side_effect = [[A, B, LEAK], [B, A], []]
    assert _paginate_dataset(client, PATH, DATES, 3) == [B, A]


def test_split_uses_updated_values_and_allows_new_observations():
    client = Mock()
    updated = dict(A, dataValue=42, stationName="new name")
    extra = dict(C, stationCode="D")
    client.post_dataset.side_effect = [[A, B, C], [updated, B], [C, extra]]
    assert _paginate_dataset(client, PATH, DATES, 3) == [updated, B, C, extra]


def test_nested_split_checks_each_parent_page():
    client = Mock()
    client.post_dataset.side_effect = [[A, C, LEAK], [A, B, C], [A], [C], [LEAK]]
    with pytest.raises(ApiError, match="2024-01-01 to 2024-01-02.*after splitting"):
        _paginate_dataset(client, PATH, dict(DATES, enddate="2024-01-04"), 3)
