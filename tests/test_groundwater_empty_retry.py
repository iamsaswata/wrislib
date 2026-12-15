from unittest.mock import Mock, patch

import pytest
import requests

from wrislib.adapters.engine import _paginate_dataset
from wrislib.config import WrisConfig
from wrislib.core.client import RETRY_DELAYS, WrisClient
from wrislib.core.datasets import get_dataset
from wrislib.exceptions import ApiError

PATH = get_dataset("groundwater").admin_path
DATES = {"startdate": "2024-01-01", "enddate": "2024-01-02"}
A = {"stationCode": "A", "dataTime": "2024-01-01T01:00:00"}
B = dict(A, stationCode="B")
LEAK = dict(A, dataTime="2024-01-03T00:00:00")


class ScriptedClient(WrisClient):
    def __init__(self, replies, retries=3, sleep_fn=None):
        super().__init__(
            config=WrisConfig(max_retries=retries),
            sleep_fn=sleep_fn if sleep_fn is not None else (lambda _: None),
        )
        self.post_dataset = Mock(side_effect=replies)


def test_no_data_envelope_recovered_with_identical_request():
    replies = [
        {"statusCode": 500, "message": "No data found for the given criteria."},
        {"statusCode": 200, "data": [A]},
    ]
    pending = []
    with WrisClient(sleep_fn=lambda _: None) as client, patch.object(client, "post_json", side_effect=replies) as post:
        assert _paginate_dataset(client, PATH, DATES, 50000, provisional=pending) == [A]
        assert post.call_count == 2
        assert post.call_args_list[0] == post.call_args_list[1]
    assert pending == []


@pytest.mark.parametrize("retries,count", [(0, 1), (1, 2), (2, 3), (8, 3)])
def test_only_outside_rows_left_provisional(retries, count):
    pending = []
    with ScriptedClient([[LEAK]] * count, retries) as client:
        assert _paginate_dataset(client, PATH, DATES, 50000, provisional=pending) == []
        assert client.post_dataset.call_count == count
    assert pending == [("2024-01-01", "2024-01-02")]


def test_recovered_full_parent_retries_each_child_independently():
    pending = []
    with ScriptedClient([[], [], [A, B, LEAK], [], [A, B], [], [], []]) as client:
        assert _paginate_dataset(client, PATH, DATES, 3, provisional=pending) == [A, B]
        assert client.post_dataset.call_count == 8
    assert pending == [("2024-01-02", "2024-01-02")]


def test_empty_budget_not_reset_by_size_fallback():
    pending = []
    with ScriptedClient([[], ApiError("server error", 500), [], []]) as client:
        assert not _paginate_dataset(client, PATH, DATES, 50000, provisional=pending)
        assert [call.args[1]["size"] for call in client.post_dataset.call_args_list] == [
            "50000", "50000", "10000", "10000"
        ]
    assert pending == [("2024-01-01", "2024-01-02")]


@pytest.mark.parametrize("status", [403, None])
def test_failure_during_retry_is_not_an_empty_result(status):
    error = ApiError("failed", status)
    if status is None:
        error.__cause__ = requests.ConnectionError()
    pending = []
    with ScriptedClient([[], error]) as client:
        with pytest.raises(ApiError, match="failed"):
            _paginate_dataset(client, PATH, DATES, 50000, provisional=pending)
        assert client.post_dataset.call_count == 2
    assert not pending


def test_mock_client_has_no_implicit_retry():
    client = Mock(spec=WrisClient)
    client.post_dataset.return_value = []
    pending = []
    assert not _paginate_dataset(client, PATH, DATES, 50000, provisional=pending)
    client.post_dataset.assert_called_once()
    assert pending == [("2024-01-01", "2024-01-02")]


def test_other_dataset_does_not_retry_empty():
    pending = []
    with ScriptedClient([[]]) as client:
        assert not _paginate_dataset(client, "/Dataset/RainFall", DATES, 50000, provisional=pending)
        client.post_dataset.assert_called_once()
    assert not pending


def test_empty_retry_uses_bounded_backoff_delays():
    delays = []
    pending = []
    with ScriptedClient([[], [], []], retries=3, sleep_fn=delays.append) as client:
        assert not _paginate_dataset(client, PATH, DATES, 50000, provisional=pending)
        assert client.post_dataset.call_count == 3
    assert delays == list(RETRY_DELAYS[:2])
    assert pending == [("2024-01-01", "2024-01-02")]
