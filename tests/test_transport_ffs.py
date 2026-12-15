from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from wrislib.config import WrisConfig
from wrislib.exceptions import ApiError
from wrislib.reservoir.operations import FfsClient


def test_ffs_verification_failure_does_not_retry_or_downgrade():
    session = Mock()
    session.get.side_effect = requests.exceptions.SSLError("certificate missing")
    with pytest.raises(ApiError, match="TLS"):
        FfsClient(session=session, config=WrisConfig()).get_raw_json("/sample")
    session.get.assert_called_once()
    assert session.get.call_args.kwargs["verify"] is True


def test_ffs_client_honors_custom_session_verify_and_config_override(tmp_path: Path):
    custom_ca = str(tmp_path / "session-ca.pem")
    config_ca = str(tmp_path / "config-ca.pem")
    ok_response = Mock(status_code=200)
    ok_response.json.return_value = []

    with requests.Session() as session:
        session.verify = custom_ca
        session.get = Mock(return_value=ok_response)
        with FfsClient(session=session, config=WrisConfig(rate_limit=0.0)) as client:
            client.get_raw_json("/sample")
        assert session.get.call_args.kwargs["verify"] == custom_ca

        session.verify = False
        session.get.reset_mock()
        with FfsClient(session=session, config=WrisConfig(rate_limit=0.0)) as client:
            client.get_raw_json("/sample")
        assert session.get.call_args.kwargs["verify"] is False

        session.verify = custom_ca
        session.get.reset_mock()
        with FfsClient(
            session=session,
            config=WrisConfig(rate_limit=0.0, verify_ssl=config_ca),
        ) as client:
            client.get_raw_json("/sample")
        assert session.get.call_args.kwargs["verify"] == config_ca
