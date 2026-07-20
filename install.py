#!/usr/bin/env python3
"""Install the Peter Zhou skill and initialize its private local runtime."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent
SKILL_ROOT = REPO_ROOT / "skills" / "peter-zhou"
RUNTIME_CONFIG = SKILL_ROOT / "scripts" / "runtime_config.py"


class InstallError(ValueError):
    pass


def run_json(command: list[str]) -> dict[str, Any]:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "command failed"
        raise InstallError(detail)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise InstallError("installer dependency returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise InstallError("installer dependency returned a non-object JSON payload")
    return payload


def agent_skill_dir(agent: str) -> Path:
    home = Path.home()
    if agent == "codex":
        return Path(os.environ.get("CODEX_HOME", str(home / ".codex"))).expanduser() / "skills"
    if agent == "claude":
        return home / ".claude" / "skills"
    if agent == "agents":
        return home / ".agents" / "skills"
    raise InstallError(f"unsupported agent: {agent}")


def ensure_skill_link(agent: str) -> dict[str, str]:
    destination = agent_skill_dir(agent) / "peter-zhou"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        if destination.resolve() != SKILL_ROOT.resolve():
            raise InstallError(f"existing skill link points elsewhere: {destination}")
        return {"agent": agent, "path": str(destination), "status": "reused"}
    if destination.exists():
        raise InstallError(f"existing non-link skill path must be moved manually: {destination}")
    destination.symlink_to(SKILL_ROOT, target_is_directory=True)
    return {"agent": agent, "path": str(destination), "status": "created"}


def configure_runtime(
    *, source_dir: Path, data_dir: Path, config_path: Path, force: bool
) -> str:
    source_dir = source_dir.expanduser().resolve()
    data_dir = data_dir.expanduser().resolve()
    config_path = config_path.expanduser().resolve()
    if config_path.exists() and not force:
        existing = run_json(
            [sys.executable, str(RUNTIME_CONFIG), "show", "--config", str(config_path), "--json"]
        )
        if (
            existing.get("source", {}).get("type") == "local"
            and existing["source"].get("directory") == str(source_dir)
            and existing.get("data_dir") == str(data_dir)
        ):
            return "reused"
        raise InstallError(
            f"runtime config already uses different paths: {config_path}; "
            "rerun with --force-config only after reviewing the existing data location"
        )

    command = [
        sys.executable,
        str(RUNTIME_CONFIG),
        "init",
        "--config",
        str(config_path),
        "--source-dir",
        str(source_dir),
        "--data-dir",
        str(data_dir),
        "--json",
    ]
    if force:
        command.append("--force")
    run_json(command)
    return "created" if not force else "updated"


def install_dependencies() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(REPO_ROOT / "requirements.txt")],
        check=False,
    )
    if result.returncode != 0:
        raise InstallError("dependency installation failed; review pip output above")


def run_checks() -> dict[str, str]:
    doctor = run_json([sys.executable, str(SKILL_ROOT / "scripts" / "doctor.py"), "--json"])
    if doctor.get("status") != "ok":
        missing = [str(item.get("name")) for item in doctor.get("checks", []) if not item.get("ok")]
        raise InstallError("doctor needs attention: " + ", ".join(missing))
    smoke = run_json([sys.executable, str(SKILL_ROOT / "scripts" / "smoke_test.py"), "--json"])
    if smoke.get("status") != "ok":
        raise InstallError("smoke test did not return status=ok")
    return {"doctor": "ok", "smoke_test": "ok"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Install the Peter Zhou Agent skill.")
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Path("~/.peter-zhou/data"))
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get("PETER_ZHOU_CONFIG", "~/.peter-zhou/config.json")),
    )
    parser.add_argument(
        "--agent",
        action="append",
        choices=["codex", "claude", "agents"],
        help="Agent host to link; repeat for more than one (default: codex)",
    )
    parser.add_argument("--install-dependencies", action="store_true")
    parser.add_argument("--force-config", action="store_true")
    parser.add_argument("--skip-checks", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    agents = list(dict.fromkeys(args.agent or ["codex"]))
    try:
        if args.install_dependencies:
            install_dependencies()
        runtime_status = configure_runtime(
            source_dir=args.source_dir,
            data_dir=args.data_dir,
            config_path=args.config,
            force=args.force_config,
        )
        links = [ensure_skill_link(agent) for agent in agents]
        checks = {"doctor": "skipped", "smoke_test": "skipped"}
        if not args.skip_checks:
            checks = run_checks()
    except InstallError as exc:
        print(f"peter-zhou-install: {exc}", file=sys.stderr)
        return 1

    payload = {
        "status": "ok",
        "agents": agents,
        "skill_links": links,
        "runtime_config": runtime_status,
        "dependencies_installed": bool(args.install_dependencies),
        "checks": checks,
        "next_step": "Open the configured Agent and say: 开始使用 Peter Zhou",
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("Peter Zhou installed.")
        print(payload["next_step"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
