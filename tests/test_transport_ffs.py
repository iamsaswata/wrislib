from unittest.mock import Mock
import requests
import pytest
from wrislib.config import WrisConfig
from wrislib.exceptions import ApiError
from wrislib.reservoir.operations import FfsClient


def test_ffs_verification_failure_does_not_retry_or_downgrade():
    session = Mock()
    session.get.side_effect = requests.exceptions.SSLError("certificate missing")
    with pytest.raises(ApiError,match="TLS"):
        FfsClient(session=session,config=WrisConfig()).get_raw_json("/sample")
    session.get.assert_called_once()
    assert session.get.call_args.kwargs["verify"] is True
