"""Which grammar engines may see dictated text.

Automatic must never send text to a service the user has not set up.
"""

import urllib.error

import pytest

from vaani import config, grammar


@pytest.fixture
def no_claude(monkeypatch, tmp_path):
    """No Claude credentials anywhere: no key, no env vars, no `ant auth login`."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))


def order(mode="hybrid", engine="auto", **grammar_settings):
    s = config.Settings()
    s.general.mode = mode
    s.grammar.engine = engine
    for key, value in grammar_settings.items():
        setattr(s.grammar, key, value)
    return grammar.GrammarCorrector(s)._engine_order()


@pytest.mark.parametrize("mode", ["hybrid", "online"])
def test_automatic_uses_only_local_engines_without_setup(no_claude, mode):
    assert order(mode) == ["ollama"]


def test_automatic_uses_claude_once_set_up(no_claude, monkeypatch):
    assert order(claude_api_key="sk-test") == ["claude", "ollama"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert order() == ["claude", "ollama"]


def test_ant_auth_login_counts_as_set_up(no_claude, tmp_path):
    (tmp_path / ".config" / "anthropic").mkdir(parents=True)
    assert order() == ["claude", "ollama"]


def test_automatic_uses_a_local_languagetool(no_claude):
    assert order(languagetool_url="http://localhost:8081/v2") == ["languagetool", "ollama"]


def test_public_languagetool_only_when_chosen(no_claude):
    assert order(engine="languagetool") == ["languagetool"]


def test_offline_never_goes_online(no_claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert order("offline") == ["ollama"]
    assert order("offline", engine="claude") == []
    assert order("offline", engine="languagetool") == []


def test_default_settings_send_no_text_online(no_claude, monkeypatch):
    """With the defaults, only the local Ollama check may touch the network."""
    urls = []

    def fake_urlopen(req, timeout=None):
        urls.append(req if isinstance(req, str) else req.full_url)
        raise urllib.error.URLError("offline in tests")

    monkeypatch.setattr(grammar.urllib.request, "urlopen", fake_urlopen)
    text, engine = grammar.GrammarCorrector(config.Settings()).correct("this are a test sentence")
    assert engine == "rules"
    assert text == "This are a test sentence."
    assert all(url.startswith("http://localhost:11434/") for url in urls), urls
