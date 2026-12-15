from datetime import date, timedelta
from unittest.mock import Mock

import pytest

from wrislib.adapters.engine import _paginate_dataset
from wrislib.core.datasets import get_dataset
from wrislib.exceptions import ApiError

PATH = get_dataset("groundwater").admin_path
DATES = {"startdate": "2024-02-27", "enddate": "2024-03-02"}


def test_split_recursively_avoids_offset_and_next_day_leaks():
    requests = []

    def fetch(path, params):
        assert params["page"] == "0"
        assert params["size"] == "3"
        assert params["districtName"] == "Nagpur"
        assert params["download"] == "false"
        first, last = params["startdate"], params["enddate"]
        requests.append((first, last))
        start = date.fromisoformat(first)
        end = date.fromisoformat(last)
        return [
            {"dataTime": f"{start + timedelta(days=day)}T23:59:59", "source": first}
            for day in range(min((end - start).days + 2, 3))
        ]

    client = Mock()
    client.post_dataset.side_effect = fetch
    params = dict(DATES, districtName="Nagpur")
    rows = _paginate_dataset(client, PATH, params, 3)
    days = [(date(2024, 2, 27) + timedelta(days=i)).isoformat() for i in range(5)]
    assert [row["dataTime"][:10] for row in rows] == days
    assert [row["source"] for row in rows] == days
    assert len(requests) == 9
    assert requests[1] == ("2024-02-27", "2024-02-29")
    assert requests[6] == ("2024-03-01", "2024-03-02")
    assert params == dict(DATES, districtName="Nagpur")


def test_single_day_saturation_stops_without_fallback():
    client = Mock()
    client.post_dataset.return_value = [{"dataTime": "2024-03-02T00:00:00"}] * 50000
    with pytest.raises(ApiError, match="single day"):
        _paginate_dataset(client, PATH, dict(DATES, startdate="2024-03-02"), 50000)
    assert client.post_dataset.call_count == 1


def test_short_page_clips_outside_dates():
    client = Mock()
    client.post_dataset.return_value = [
        {"dataTime": "2024-02-26T23:59:59"},
        {"dataTime": "2024-02-27 00:00:00"},
        {"dataTime": "2024-03-02T23:59:59.999+05:30"},
        {"dataTime": "2024-03-03T00:00:00"},
    ]
    assert _paginate_dataset(client, PATH, DATES, 50000) == client.post_dataset.return_value[1:3]


def test_other_dataset_keeps_offset():
    client = Mock()
    client.post_dataset.side_effect = [[{"event": 1}], []]
    assert _paginate_dataset(client, "/Dataset/RainFall", DATES, 1) == [{"event": 1}]
    assert [call.args[1]["page"] for call in client.post_dataset.call_args_list] == ["0", "1"]


def test_split_children_retry_full_page_size_after_parent_fallback():
    seen = []
    day1_rows = [
        {"stationCode": f"S{i}", "dataTime": "2024-03-01T00:00:00", "agencyName": "CGWB", "datatypeCode": "GGZ"}
        for i in range(1500)
    ]
    day2_rows = [
        {"stationCode": f"D2_{i}", "dataTime": "2024-03-02T00:00:00", "agencyName": "CGWB", "datatypeCode": "GGZ"}
        for i in range(200)
    ]

    def fetch(path, params):
        first, last, size = params["startdate"], params["enddate"], int(params["size"])
        seen.append((first, last, size))
        if first == "2024-03-01" and last == "2024-03-02":
            if size > 1000:
                raise ApiError("Server timeout", status_code=504)
            return day1_rows[:1000]
        if first == "2024-03-01" and last == "2024-03-01":
            return day1_rows[:size]
        if first == "2024-03-02" and last == "2024-03-02":
            return day2_rows[:size]
        return []

    client = Mock()
    client.post_dataset.side_effect = fetch
    rows = _paginate_dataset(client, PATH, {"startdate": "2024-03-01", "enddate": "2024-03-02"}, 50000)
    assert len(rows) == 1700
    assert seen == [
        ("2024-03-01", "2024-03-02", 50000),
        ("2024-03-01", "2024-03-02", 10000),
        ("2024-03-01", "2024-03-02", 1000),
        ("2024-03-01", "2024-03-01", 50000),
        ("2024-03-02", "2024-03-02", 50000),
    ]
