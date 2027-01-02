"""The Claude card on the real Settings page in a real browser (headless Chrome, skipped without it), on temporary files with the network cut."""
import json
import os
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

import agentlog
import browserdrive
import config
import dashboard
import footagestore
import llm
import webauth

pytestmark = pytest.mark.skipif(not browserdrive.CHROME, reason="needs Chrome")
KEY = "sk-ant-api03-" + "a1B2" * 12  # a stand-in, never a real key


@pytest.fixture
def app(tmp_path, monkeypatch):
    (tmp_path / "out").mkdir()
    (tmp_path / "llm.json").write_text("{}")
    for mod, attr, value in ((config, "OUT", tmp_path / "out"), (footagestore, "ROOT", tmp_path / "footage"), (llm, "USAGE_FILE", tmp_path / "usage.json"),
                             (llm, "CONFIG_FILE", tmp_path / "llm.json"), (llm, "SETTINGS_FILE", tmp_path / "settings.json"), (dashboard, "SETTINGS", tmp_path / "settings.json"),
                             (llm, "ANTHROPIC_STATUS_FILE", tmp_path / "status.json"), (llm, "_costs_file", lambda: tmp_path / "costs.json"), (webauth, "DATA", tmp_path),
                             (webauth, "AUTH_FILE", tmp_path / "auth.json"), (webauth, "SECRET_FILE", tmp_path / "auth_secret"), (webauth, "SESSIONS_FILE", tmp_path / "sessions.json"),
                             (agentlog, "FILE", tmp_path / "events.jsonl"), (llm, "anthropic_models", lambda key, client=None: ["claude-haiku-5-5", "claude-sonnet-5-5"])):
        monkeypatch.setattr(mod, attr, value)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def no_network(*a, **k):
        raise requests.ConnectionError("blocked in tests")

    monkeypatch.setattr(requests.sessions.Session, "request", no_network)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.H)
    monkeypatch.setattr(dashboard, "PORT", srv.server_address[1])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = browserdrive.Browser()
    try:
        yield b, f"http://127.0.0.1:{srv.server_address[1]}", tmp_path
    finally:
        b.close()
        srv.shutdown()


def button(text):
    return f"[...document.querySelectorAll('#anthropickey button')].find(x => x.textContent.trim() === '{text}')"


def card(b):
    return b.js("document.getElementById('anthropickey').innerText")


def test_save_test_switch_on_and_remove_by_clicking(app):
    b, url, tmp = app
    b.open(url + "/#settings")
    b.until("!!document.getElementById('anthropickey')")
    b.js("openSetting('anthropickey')")  # every settings card starts closed
    b.until("document.getElementById('anthropickey')?.open === true")
    assert "Not configured" in card(b) and b.js("document.getElementById('ank').type") == "password"
    b.js(f"document.getElementById('ank').value = '{KEY}'")
    b.click(button("Save key"))
    b.until("document.getElementById('anthropickey').innerText.includes('A key is saved and hidden')")
    assert b.js("document.getElementById('ank').value") == "" and KEY not in b.js("document.documentElement.outerHTML")
    b.click(button("Test connection"))
    b.until("document.getElementById('an_script') && document.getElementById('an_script').options.length === 3")
    assert "Connected" in card(b)
    b.js("document.getElementById('an_script').value = 'claude-sonnet-5-5'; document.getElementById('an_on').checked = true; document.getElementById('an_cap').value = '2'")
    b.click(button("Save Claude settings"))
    b.until("document.getElementById('an_on') && document.getElementById('an_on').checked && document.getElementById('an_cap').value === '2'")
    cfg = json.loads((tmp / "llm.json").read_text())
    assert cfg["anthropic_on"] is True and cfg["anthropic_models"]["script"] == "claude-sonnet-5-5" and cfg["anthropic_daily_usd"] == 2
    if os.getenv("CARD_SHOT"):
        b.js("document.getElementById('anthropickey').scrollIntoView()")
        b.shot(os.environ["CARD_SHOT"])
    b.click(button("Remove"))
    assert json.loads((tmp / "settings.json").read_text())["anthropic_key"] == KEY  # one click only arms it
    b.click(button("Click again to remove"))
    b.until("document.getElementById('anthropickey').innerText.includes('No key saved yet')")
    assert "anthropic_key" not in json.loads((tmp / "settings.json").read_text())
    assert b.errors() == "[]"
