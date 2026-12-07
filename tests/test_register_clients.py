"""scripts/register_mcp_clients.py: per-agent MCP registration on a fake home."""

import importlib.util
import json
import os
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "register_mcp_clients.py"


@pytest.fixture
def reg(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "AppData" / "Roaming").mkdir(parents=True)
    (home / "AppData" / "Local").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    spec = importlib.util.spec_from_file_location("register_mcp_clients", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, home


ARGS = ["--exe=C:\\Py\\python.exe", "--progid=DELMIA.Application", "--library=C:\\Lib"]


def test_auto_detects_only_installed_agents(reg, capsys):
    module, home = reg
    (home / ".cursor").mkdir()
    (home / ".gemini" / "antigravity").mkdir(parents=True)
    assert module.main(["--clients=auto", *ARGS]) == 0
    out = capsys.readouterr().out
    assert "Cursor" in out and "Gemini CLI" in out and "Antigravity" in out
    assert "Windsurf" not in out and "Codex" not in out
    cursor = json.loads((home / ".cursor" / "mcp.json").read_text())
    assert cursor["mcpServers"]["catia-v5"] == {
        "command": "C:\\Py\\python.exe",
        "args": ["-m", "catia_mcp"],
        "env": {"CATIA_MCP_PROGID": "DELMIA.Application", "DELMIA_USER_LIBRARY": "C:\\Lib",
                "CATIA_MCP_TOOLSET": "layout"},
    }
    gemini = json.loads((home / ".gemini" / "settings.json").read_text())
    assert "CATIA_MCP_TOOLSET" not in gemini["mcpServers"]["catia-v5"]["env"]


def test_json_merge_keeps_other_settings_and_backs_up(reg):
    module, home = reg
    cfg = home / ".gemini" / "settings.json"
    cfg.parent.mkdir()
    cfg.write_text('\ufeff{"security": {"auth": "x"}, "mcpServers": {"other": {"command": "y"}}}', encoding="utf-8")
    module.main(["--clients=gemini", *ARGS])
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["security"] == {"auth": "x"}
    assert set(data["mcpServers"]) == {"other", "catia-v5"}
    assert (home / ".gemini" / "settings.json.bak").exists()


def test_vscode_uses_servers_key_and_stdio_type(reg):
    module, home = reg
    module.main(["--clients=vscode", *ARGS])
    data = json.loads((home / "AppData" / "Roaming" / "Code" / "User" / "mcp.json").read_text())
    assert data["servers"]["catia-v5"]["type"] == "stdio"


def test_codex_toml_is_replaced_not_duplicated(reg):
    module, home = reg
    cfg = home / ".codex" / "config.toml"
    cfg.parent.mkdir()
    cfg.write_text(
        'model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "node"\n\n'
        "[mcp_servers.catia-v5]\ncommand = 'old'\n\n[mcp_servers.catia-v5.env]\nA = '1'\n\n"
        "[features]\nx = true\n",
        encoding="utf-8",
    )
    module.main(["--clients=codex", *ARGS])
    module.main(["--clients=codex", *ARGS])
    text = cfg.read_text(encoding="utf-8")
    assert text.count("[mcp_servers.catia-v5]") == 1
    assert "'old'" not in text and "[mcp_servers.catia-v5.env]" not in text
    assert 'model = "gpt-5"' in text and "[mcp_servers.other]" in text and "[features]\nx = true" in text
    assert "command = 'C:\\Py\\python.exe'" in text
    assert "env = { CATIA_MCP_PROGID = 'DELMIA.Application', DELMIA_USER_LIBRARY = 'C:\\Lib' }" in text
    module.main(["--clients=codex", "--toolset=layout", *ARGS])
    text = cfg.read_text(encoding="utf-8")
    assert "CATIA_MCP_TOOLSET = 'layout'" in text and text.count("[mcp_servers.catia-v5]") == 1
    tomllib = pytest.importorskip("tomllib")
    parsed = tomllib.loads(text)
    assert parsed["mcp_servers"]["catia-v5"]["args"] == ["-m", "catia_mcp"]
    assert parsed["features"]["x"] is True


def test_claude_desktop_store_install_and_unknown_client(reg):
    module, home = reg
    store = home / "AppData" / "Local" / "Packages" / "Claude_abc123"
    store.mkdir(parents=True)
    module.main(["--clients=claude-desktop", *ARGS])
    cfg = store / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
    assert json.loads(cfg.read_text())["mcpServers"]["catia-v5"]["args"] == ["-m", "catia_mcp"]
    with pytest.raises(SystemExit):
        module.main(["--clients=notanagent", *ARGS])


def test_skip_and_list(reg, capsys):
    module, home = reg
    (home / ".cursor").mkdir()
    assert module.main(["--clients=auto", "--skip=cursor", *ARGS]) == 0
    assert not (home / ".cursor" / "mcp.json").exists()
    module.main(["--list"])
    assert "detected  cursor" in capsys.readouterr().out
    assert os.environ["APPDATA"].startswith(str(home))
