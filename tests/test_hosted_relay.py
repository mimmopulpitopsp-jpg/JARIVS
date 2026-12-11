import pytest

from core.hosted_relay import HostedRelay


def test_hosted_relay_requires_https_for_remote_hosts():
    with pytest.raises(ValueError, match="HTTPS"):
        HostedRelay("http://jarvis.example.net", "secret", lambda _: None)


def test_hosted_relay_allows_local_http_for_development():
    relay = HostedRelay("http://localhost:8888", "secret", lambda _: None)
    assert relay._functions_url == "http://localhost:8888/.netlify/functions"


def test_hosted_relay_requires_a_secret():
    with pytest.raises(ValueError, match="secret"):
        HostedRelay("https://jarvis.example.net", "", lambda _: None)
