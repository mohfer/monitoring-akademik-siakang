"""Unit Tests untuk Scraper Library (Playwright-based).

Tests cover:
- Resp adapter helper
- IPv4 socket enforcement

(SiakangScraper was removed — /check-semesters now uses the siakang
library directly, so its tests went with it.)
"""

import pytest
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scraper_lib import Resp


def make_resp(text="", url="https://siakang.untirta.ac.id", status_code=200):
    return Resp(text=text, url=url, status_code=status_code)


class TestRespAdapter:
    """Tests for the requests-like Resp adapter."""

    def test_ok_property(self):
        assert make_resp(status_code=200).ok is True
        assert make_resp(status_code=302).ok is True
        assert make_resp(status_code=404).ok is False

    def test_json_parsing(self):
        resp = make_resp(text='{"a": 1, "b": [2, 3]}')
        assert resp.json() == {"a": 1, "b": [2, 3]}


class TestIPv4Enforcement:
    """Tests for IPv4 enforcement."""

    def test_socket_patched(self):
        """Test that socket.getaddrinfo is patched for IPv4."""
        import socket
        import scraper_lib  # noqa: F401  (imports and patches socket)

        assert socket.getaddrinfo is scraper_lib.getaddrinfo_ipv4


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
