"""Streamlit start-up smoke tests.

1. AppTest runs app/main.py in-process and checks it renders without exceptions.
2. A real headless server is started and its health endpoint must answer "ok".
"""

import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from streamlit.testing.v1 import AppTest

from smartshop import APP_NAME


def test_main_renders_default_page_without_exception(project_root):
    at = AppTest.from_file(str(project_root / "app" / "main.py"), default_timeout=30).run()
    assert not at.exception, at.exception
    assert at.title[0].value == "Dashboard"
    assert any(APP_NAME in c.value for c in at.caption)
    assert any("dashboard is not available" in i.value for i in at.info)       # empty DEMO database: explained


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.slow
def test_streamlit_server_starts_and_reports_healthy(project_root):
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app/main.py", "--server.headless", "true",
         "--server.port", str(port)],
        cwd=project_root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.time() + 45
        body = None
        while time.time() < deadline and body is None:
            try:
                # ProxyHandler({}) bypasses any HTTP(S)_PROXY settings for this local request.
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as r:
                    body = r.read().decode()
            except OSError:
                if proc.poll() is not None:
                    pytest.fail("Streamlit exited early:\n" + proc.stdout.read())
                time.sleep(0.5)
        assert body == "ok"
    finally:
        proc.terminate()
        proc.wait(timeout=15)
