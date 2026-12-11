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
