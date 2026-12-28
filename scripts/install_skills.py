#!/usr/bin/env python3
"""Install the kit's three paper-reading skills into Codex, Claude Code or an Orca bot.

Python 3.9+, standard library only. Existing skill folders are backed up first,
extra files the user added inside them are kept, and every copied file is
verified byte for byte afterwards.
"""

from __future__ import annotations

import argparse
import datetime
import os
import shutil
import sys
import tempfile
from pathlib import Path

if sys.version_info < (3, 9):
    raise SystemExit("需要 Python 3.9 或更高版本")

KIT = Path(__file__).resolve().parent.parent
SOURCE = KIT / "skills"
NAMES = ("research-wiki", "daily-domain-papers", "paper-deep-reader")
SKIP = {"__pycache__", ".DS_Store"}


def skill_files(name: str) -> dict[Path, bytes]:
    root = SOURCE / name
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(SOURCE)
        if any(part in SKIP for part in rel.parts) or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raise SystemExit(f"仓库内不应有符号链接: {rel}")
        if path.is_file():
            files[rel] = path.read_bytes()
    head = files.get(Path(name) / "SKILL.md", b"")
    if f"name: {name}\n".encode() not in head:
        raise SystemExit(f"{name}/SKILL.md 缺失或名称不匹配")
    for rel, data in files.items():
        if rel.suffix == ".py":
            compile(data, str(rel), "exec")
    return files


def targets(args: argparse.Namespace) -> list[tuple[str, Path]]:
    chosen = []
    kinds = args.target or ["codex"]
    if "all" in kinds:
        kinds = ["codex", "claude"] + (["orca-bot"] if args.bot_dir else [])
    for kind in dict.fromkeys(kinds):
        if kind == "codex":
            home = Path(args.codex_home or os.environ.get("CODEX_HOME") or "~/.codex")
            chosen.append(("Codex", home.expanduser() / "skills"))
        elif kind == "claude":
            home = Path(args.claude_home or "~/.claude")
            chosen.append(("Claude Code", home.expanduser() / "skills"))
        elif kind == "orca-bot":
            if not args.bot_dir:
                raise SystemExit("--target orca-bot 需要 --bot-dir ~/.orca/bots/<机器人文件夹>")
            bot = Path(args.bot_dir).expanduser()
            if not (bot / "SOUL.md").is_file():
                raise SystemExit(f"{bot} 不像 Orca 机器人目录（缺少 SOUL.md），请先在 Orca 里创建机器人")
            chosen.append(("Orca 机器人", bot / "skills"))
    return [(label, Path(os.path.abspath(path))) for label, path in chosen]


def status(skills: Path, name: str, files: dict[Path, bytes]) -> str:
    dest = skills / name
    if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
        raise SystemExit(f"目标路径是链接或文件，已停止: {dest}")
    for rel in files:
        target = skills / rel
        if target.is_symlink() or target.parent.is_symlink():
            raise SystemExit(f"目标含符号链接，已停止: {target}")
    if all((skills / rel).is_file() and (skills / rel).read_bytes() == data for rel, data in files.items()):
        return "same"
    return "update" if dest.exists() else "install"


def install(label: str, skills: Path, todo: list[str], files: dict[Path, bytes], backup_root: Path) -> None:
    skills.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup = backup_root / stamp / label.replace(" ", "-")
    with tempfile.TemporaryDirectory(dir=skills.parent, prefix=".kit-skills-") as tmp:
        stage = Path(tmp)
        for name in todo:
            if (skills / name).exists():
                # Keep files the user added; overwrite only the kit's own files.
                shutil.copytree(skills / name, stage / name, symlinks=True)
            for rel, data in files.items():
                if rel.parts[0] != name:
                    continue
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                (stage / rel).write_bytes(data)
        moved = []
        try:
            for name in todo:
                if (skills / name).exists():
                    backup.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(skills / name), str(backup / name))
                    print(f"  原版已备份到 {backup / name}")
                moved.append(name)
                (stage / name).rename(skills / name)
            for rel, data in files.items():
                if rel.parts[0] in todo and (skills / rel).read_bytes() != data:
                    raise RuntimeError(f"安装校验失败 {rel}")
        except BaseException:
            for name in reversed(moved):
                if (skills / name).exists():
                    shutil.rmtree(skills / name)
                if (backup / name).exists():
                    shutil.move(str(backup / name), str(skills / name))
            raise


def main() -> int:
    ap = argparse.ArgumentParser(description="安装论文 skills（research-wiki、daily-domain-papers、paper-deep-reader）")
    ap.add_argument("--target", action="append", choices=["codex", "claude", "orca-bot", "all"],
                    help="安装位置，可重复；默认 codex。all = codex + claude（给了 --bot-dir 时再加机器人）")
    ap.add_argument("--codex-home", help="Codex 主目录，默认 $CODEX_HOME 或 ~/.codex")
    ap.add_argument("--claude-home", help="Claude Code 主目录，默认 ~/.claude")
    ap.add_argument("--bot-dir", help="Orca 机器人目录，如 ~/.orca/bots/bot")
    ap.add_argument("--backup-dir", help="备份目录，默认 ~/.local/state/orca-paper-reading-kit/backups")
    ap.add_argument("--check", action="store_true", help="只检查是否需要安装或更新，不写任何文件；需要时退出码为 1")
    args = ap.parse_args()

    files: dict[Path, bytes] = {}
    for name in NAMES:
        files.update(skill_files(name))
    backup_root = Path(args.backup_dir or "~/.local/state/orca-paper-reading-kit/backups").expanduser()
    pending = False
    for label, skills in targets(args):
        print(f"{label} 技能目录 {skills}")
        todo = []
        for name in NAMES:
            state = status(skills, name, {k: v for k, v in files.items() if k.parts[0] == name})
            print(f"  {name}: " + {"same": "已是此版本", "update": "待更新", "install": "待安装"}[state])
            if state != "same":
                todo.append(name)
        if not todo:
            continue
        pending = True
        if not args.check:
            install(label, skills, todo, files, backup_root)
            print(f"  已安装并逐字节校验: {', '.join(todo)}")
    if args.check:
        return int(pending)
    print("完成。请新开 Codex / Claude Code / Orca 对话让新技能生效。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
