import os
import re

import pytest
import yaml
from fastapi.testclient import TestClient

import app as web
from imggen.config import load_config


def test_api_key_settings_validate_before_save_and_do_not_echo(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setattr(web, "keychain_available", lambda: True)
    checked, saved = [], []

    def validate(key):
        checked.append(key)
        if key == "not-valid":
            raise ValueError("密钥无效")

    monkeypatch.setattr(web, "validate_api_key", validate)
    monkeypatch.setattr(web, "save_keychain_key", saved.append)
    cfg = load_config()
    cfg.update(workspace=str(tmp_path), demo_mode=False)
    app = web.create_app(cfg)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    page = client.get("/settings").text
    token = re.search(r'name="token" value="([^"]+)"', page)[1]
    assert 'type="password"' in page
    target = "/settings/openai-key"
    key = "sk-test-no-real-credential"
    origin = {"Origin": "http://127.0.0.1:8765"}
    assert client.post(target, data={"key": key, "token": token},
                       headers={"Origin": "https://example.com"}).status_code == 403
    assert client.post(target, data={"key": key, "token": "wrong"}, headers=origin).status_code == 403
    assert not checked and not saved
    assert "密钥无效" in client.post(target, data={"key": "not-valid", "token": token}, headers=origin).text
    assert not saved
    result = client.post(target, data={"key": key, "token": token}, headers=origin)
    assert "API 密钥已验证并保存" in result.text
    assert saved == [key] and os.environ.get("OPENAI_API_KEY") == key
    assert key not in result.text and key not in str(result.url)


@pytest.mark.parametrize("initial_demo", [False, True])
def test_settings_only_leave_demo_after_explicit_switch(tmp_path, monkeypatch, initial_demo):
    cfg = load_config(web.ROOT / "config.example.yaml")
    cfg.update(workspace=str(tmp_path / "workspace"), demo_mode=initial_demo)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setattr(web, "ROOT", tmp_path)
    app = web.create_app(cfg)
    client = TestClient(app)

    page = client.get("/settings").text
    assert 'name="demo_mode"' not in page
    assert ('name="enable_live"' in page) == initial_demo
    for fields in ({"budget": "14"}, {"demo_mode": "on"}):
        assert client.post("/settings", data=fields, follow_redirects=False).status_code == 303
        assert load_config(config_path)["demo_mode"] is initial_demo
        assert app.state.core.cfg["demo_mode"] is initial_demo

    if initial_demo:
        assert "按用量计费" in page
        assert client.post("/settings", data={"enable_live": "1"}, follow_redirects=False).status_code == 303
        assert load_config(config_path)["demo_mode"] is False
        assert app.state.core.cfg["demo_mode"] is False
        assert 'name="enable_live"' not in client.get("/settings").text
