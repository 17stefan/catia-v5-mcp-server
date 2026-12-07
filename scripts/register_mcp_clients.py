"""Register the catia-v5 MCP server in the AI agents installed on this machine.

Usable on its own:

    python scripts/register_mcp_clients.py                 # every detected agent
    python scripts/register_mcp_clients.py --clients cursor,codex
    python scripts/register_mcp_clients.py --list          # show what is detected

Each config file is backed up to <file>.bak before it is changed, and only the
"catia-v5" entry is added or replaced; everything else in the file is kept.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys

NAME = "catia-v5"
HOME = os.path.expanduser("~")
APPDATA = os.environ.get("APPDATA", os.path.join(HOME, "AppData", "Roaming"))
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))


def _join(*parts: str) -> str:
    return os.path.join(*parts)


def _claude_desktop_paths() -> list[str]:
    # Microsoft Store (MSIX) installs keep %APPDATA% in a per-package folder;
    # which copy the app reads depends on how it was installed, so write both.
    paths = [
        _join(package, "LocalCache", "Roaming", "Claude", "claude_desktop_config.json")
        for package in sorted(glob.glob(_join(LOCALAPPDATA, "Packages", "Claude_*")))
        if os.path.isdir(package)
    ]
    paths.append(_join(APPDATA, "Claude", "claude_desktop_config.json"))
    return paths


# Agents that cap the number of tools (Cursor ~40, Copilot 128 in total,
# Windsurf / Antigravity 100) or where context is scarce (Claude Desktop on
# Free) get the reduced "layout" tool set by default (36 tools instead of 117).
LAYOUT_BY_DEFAULT = {"cursor", "vscode", "windsurf", "antigravity", "claude-desktop"}

# client -> label, detection folder, config paths, JSON root key or "toml", entry style
CLIENTS: dict[str, dict] = {
    "claude-code": {"label": "Claude Code", "detect": _join(HOME, ".claude"),
                    "paths": lambda: [_join(HOME, ".claude.json")], "key": "mcpServers", "style": "claude-code"},
    "claude-desktop": {"label": "Claude Desktop", "detect": None,
                       "paths": _claude_desktop_paths, "key": "mcpServers", "style": "plain"},
    "cursor": {"label": "Cursor", "detect": _join(HOME, ".cursor"),
               "paths": lambda: [_join(HOME, ".cursor", "mcp.json")], "key": "mcpServers", "style": "plain"},
    "vscode": {"label": "VS Code (GitHub Copilot)", "detect": _join(APPDATA, "Code", "User"),
               "paths": lambda: [_join(APPDATA, "Code", "User", "mcp.json")], "key": "servers", "style": "vscode"},
    "cline": {"label": "Cline (VS Code)",
              "detect": _join(APPDATA, "Code", "User", "globalStorage", "saoudrizwan.claude-dev"),
              "paths": lambda: [_join(APPDATA, "Code", "User", "globalStorage", "saoudrizwan.claude-dev",
                                      "settings", "cline_mcp_settings.json")],
              "key": "mcpServers", "style": "cline"},
    "windsurf": {"label": "Windsurf", "detect": _join(HOME, ".codeium", "windsurf"),
                 "paths": lambda: [_join(HOME, ".codeium", "windsurf", "mcp_config.json")],
                 "key": "mcpServers", "style": "plain"},
    "gemini": {"label": "Gemini CLI", "detect": _join(HOME, ".gemini"),
               "paths": lambda: [_join(HOME, ".gemini", "settings.json")], "key": "mcpServers", "style": "plain"},
    "antigravity": {"label": "Google Antigravity", "detect": _join(HOME, ".gemini", "antigravity"),
                    "paths": lambda: [_join(HOME, ".gemini", "antigravity", "mcp_config.json")],
                    "key": "mcpServers", "style": "plain"},
    "codex": {"label": "OpenAI Codex (CLI / app / IDE)", "detect": _join(HOME, ".codex"),
              "paths": lambda: [_join(HOME, ".codex", "config.toml")], "key": "toml", "style": "toml"},
}


def detected(client: str) -> bool:
    spec = CLIENTS[client]
    if client == "claude-desktop":
        return bool(glob.glob(_join(LOCALAPPDATA, "Packages", "Claude_*"))) or os.path.isdir(
            _join(APPDATA, "Claude"))
    return os.path.isdir(spec["detect"])


def entry(style: str, exe: str, env: dict[str, str]) -> dict:
    base = {"command": exe, "args": ["-m", "catia_mcp"], "env": env}
    if style in ("vscode", "claude-code"):
        return {"type": "stdio", **base}
    if style == "cline":
        return {**base, "disabled": False, "autoApprove": []}
    return base


def _backup(path: str) -> None:
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")


def write_json(path: str, key: str, value: dict) -> None:
    data: dict = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read().strip()
        if text:
            data = json.loads(text)
    _backup(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data.setdefault(key, {})[NAME] = value
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def _toml_str(value: str) -> str:
    return "'" + value + "'" if "'" not in value else json.dumps(value)


def write_toml(path: str, exe: str, env: dict[str, str]) -> None:
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    # drop an existing [mcp_servers.catia-v5] / [mcp_servers.catia-v5.*] block
    pattern = re.compile(
        r"^\[mcp_servers\.(?:\"catia-v5\"|catia-v5)(?:\.[^\]]+)?\]\s*\n(?:(?!^\[).*\n?)*",
        re.MULTILINE,
    )
    text = pattern.sub("", text).rstrip() + "\n" if text.strip() else ""
    env_items = ", ".join(f"{k} = {_toml_str(v)}" for k, v in env.items())
    block = (
        f"\n[mcp_servers.{NAME}]\n"
        f"command = {_toml_str(exe)}\n"
        f"args = ['-m', 'catia_mcp']\n"
        f"env = {{ {env_items} }}\n"
    )
    _backup(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text + block)


def register(client: str, exe: str, env: dict[str, str]) -> list[str]:
    spec = CLIENTS[client]
    done = []
    for path in dict.fromkeys(spec["paths"]()):
        if spec["style"] == "toml":
            write_toml(path, exe, env)
        else:
            write_json(path, spec["key"], entry(spec["style"], exe, env))
        done.append(path)
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clients", default="auto",
                        help="auto (detected), all, or a comma list of: " + ", ".join(CLIENTS))
    parser.add_argument("--exe", default=sys.executable, help="Python that has catia_mcp installed")
    parser.add_argument("--progid", default="DELMIA.Application")
    parser.add_argument("--library", default="", help="User library folder (DELMIA_USER_LIBRARY)")
    parser.add_argument("--skip", default="", help="Comma list of clients to leave alone")
    parser.add_argument("--toolset", default="auto", choices=["auto", "full", "layout"],
                        help="auto: 'layout' (36 tools) for agents with tool limits, else 'full'")
    parser.add_argument("--list", action="store_true", help="Only show which agents are detected")
    args = parser.parse_args(argv)

    if args.list:
        for client, spec in CLIENTS.items():
            print(f"{'detected' if detected(client) else '-       '}  {client:15} {spec['label']}")
        return 0

    if args.clients == "auto":
        clients = [c for c in CLIENTS if detected(c)]
    elif args.clients == "all":
        clients = list(CLIENTS)
    else:
        clients = [c.strip() for c in args.clients.split(",") if c.strip()]
        unknown = [c for c in clients if c not in CLIENTS]
        if unknown:
            parser.error(f"unknown client(s): {', '.join(unknown)}")
    skip = {c.strip() for c in args.skip.split(",") if c.strip()}
    clients = [c for c in clients if c not in skip]

    base_env = {"CATIA_MCP_PROGID": args.progid}
    if args.library:
        base_env["DELMIA_USER_LIBRARY"] = args.library

    if not clients:
        print("No supported AI agent detected. Use --clients <name> to configure one anyway.")
        return 0
    failures = 0
    for client in clients:
        toolset = args.toolset
        if toolset == "auto":
            toolset = "layout" if client in LAYOUT_BY_DEFAULT else "full"
        env = dict(base_env)
        if toolset == "layout":
            env["CATIA_MCP_TOOLSET"] = "layout"
        try:
            for path in register(client, args.exe, env):
                print(f"[ok]   {CLIENTS[client]['label']} ({toolset} tools): {path}")
        except Exception as exc:  # keep going for the other agents
            failures += 1
            print(f"[fail] {CLIENTS[client]['label']}: {exc}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
