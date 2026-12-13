import importlib.util
import ssl
import urllib.error
from pathlib import Path


def installer():
    path = Path(__file__).resolve().parents[1] / "scripts" / "install_japanese_direct.py"
    spec = importlib.util.spec_from_file_location("install_japanese_direct", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_incomplete_certificate_chain_asks_windows_to_fetch_it(monkeypatch):
    module = installer()
    calls = []

    def fail(*args, **kwargs):
        raise urllib.error.URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))

    monkeypatch.setattr(module.urllib.request, "urlopen", fail)
    monkeypatch.setattr(module.subprocess, "run", lambda command, **kwargs: calls.append((command, kwargs["env"])))
    module.ensure_certificate_chain("https://example.test/model.zip")
    assert calls and calls[0][0][0] == "powershell"
    assert calls[0][1]["GREPZZ_CERT_URL"] == "https://example.test/model.zip"


def test_other_network_errors_are_left_to_the_download(monkeypatch):
    module = installer()
    calls = []

    def fail(*args, **kwargs):
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(module.urllib.request, "urlopen", fail)
    monkeypatch.setattr(module.subprocess, "run", lambda *args, **kwargs: calls.append(args))
    module.ensure_certificate_chain("https://example.test/model.zip")
    assert calls == []
