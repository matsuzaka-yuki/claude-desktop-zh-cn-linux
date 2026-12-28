#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Claude Desktop 中文补丁 —— Linux 适配版

上游 javaht/claude-desktop-zh-cn 已内置 Linux 流程（scripts/patch_linux_asar.py），
本脚本只负责 Linux 布局下的构建、备份与安装：

    stage   [zh-CN|zh-TW|zh-HK]   生成中文资源到 ./build/（无需 root）
    install [zh-CN|zh-TW|zh-HK]   备份并安装到系统目录（需要 sudo 密码）
    uninstall                     从备份还原英文原版
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPO = BASE / "vendor" / "upstream"
sys.path.insert(0, str(REPO / "scripts"))
import patch_claude_zh_cn as p  # noqa: E402
import patch_linux_asar as linux  # noqa: E402

RES = Path(os.environ.get("CLAUDE_RESOURCES", "/usr/lib/claude-desktop/resources"))
APP_DIR = RES.parent
BUILD = BASE / "build"
CONFIGS = [
    Path.home() / ".config" / "Claude" / "config.json",
    Path.home() / ".config" / "Claude-3p" / "config.json",
]
RUNTIME_LOCALES = {"zh-CN": "zh-Hans", "zh-TW": "zh-Hant", "zh-HK": "zh-Hant"}


def die(msg: str) -> None:
    raise SystemExit(f"错误: {msg}")


def app_version() -> str:
    """从 app.asar 的 package.json 取版本（/usr/lib/claude-desktop/version 升级后不会更新）。"""
    src = RES / "app.asar"
    try:
        data = src.read_bytes()
        _hs, _h, header = p.read_asar_header(data, src)
        blob = p.read_asar_entry(data, _hs, header, "package.json")
        if blob:
            return json.loads(blob).get("version", "unknown")
    except (OSError, ValueError):
        pass
    try:
        return (APP_DIR / "version").read_text().strip()
    except OSError:
        return "unknown"


def quit_app() -> None:
    pattern = f"^{re.escape(str(APP_DIR))}/"
    if subprocess.run(["pgrep", "-f", pattern], capture_output=True).returncode == 0:
        print("  关闭正在运行的 Claude Desktop…")
        subprocess.run(["pkill", "-f", pattern], check=False)
        time.sleep(2)


def build(lang: str, out_dir: Path) -> None:
    if lang not in RUNTIME_LOCALES:
        die(f"不支持的语言: {lang}")
    for name in ("app.asar", "ion-dist.asar"):
        if not (RES / name).is_file():
            die(f"未找到 {RES / name}")

    print("[1/3] 前端汉化（白名单 / 硬编码文案 / 词库 / 动态层）")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_ion = out_dir / "ion-dist.asar"
    linux.patch(RES, lang, out_ion)

    print("[2/3] 壳层词库补全")
    runtime_locale = RUNTIME_LOCALES[lang]
    # Linux 版 Electron 不校验 ElectronAsarIntegrity 字典
    p.update_electron_asar_integrity = lambda *a, **k: None
    with tempfile.TemporaryDirectory(prefix="zh-shell-") as tmp:
        work = Path(tmp)
        fake_res = work / "Claude.app/Contents/Resources"
        fake_res.mkdir(parents=True)
        shutil.copy2(RES / "app.asar", fake_res / "app.asar")
        patched = p.patch_desktop_shell_asar(work / "Claude.app", lang, runtime_locale)
        shutil.copy2(fake_res / "app.asar", out_dir / "app.asar")
        if not patched:
            print(f"  官方 {runtime_locale} 壳层词库无需补全")

    # 结构自检：词库存在
    print("[3/3] 结构自检")
    checks = (
        (out_ion, [f"i18n/{runtime_locale}.json", f"i18n/dynamic/{runtime_locale}.json"]),
        (out_dir / "app.asar", [f"resources/i18n/{runtime_locale}.json"]),
    )
    for path, must in checks:
        data = path.read_bytes()
        _hs, _s, header = p.read_asar_header(data, path)
        paths = {r for r, _e in p.walk_asar_entries(header)}
        missing = [m for m in must if m not in paths]
        if missing:
            die(f"{path.name} 结构自检失败，缺少 {missing}")
        print(f"  {path.name}: {len(paths)} 条目，大小 {path.stat().st_size / 1048576:.0f} MB ✓")
    print(f"构建完成: {out_dir}")


def stage(lang: str) -> None:
    build(lang, BUILD)
    print(f"\n已生成: {BUILD}/{{app.asar,ion-dist.asar}}")
    print("安装: ./install.sh " + lang)


def install(lang: str) -> None:
    if os.geteuid() == 0:
        die("请以普通用户运行（脚本自行调用 sudo）")
    quit_app()
    build(lang, BUILD)

    print("[安装] 备份原始文件并写入系统目录（sudo）")
    ver = app_version()
    try:
        backup_ver = (RES / ".zh-orig-version").read_text().strip()
    except OSError:
        backup_ver = ""
    # 包升级后旧备份属于上一个版本，还原会覆盖掉新包文件，必须重做备份
    refresh = "1" if backup_ver != ver else "0"
    if refresh == "1":
        print(f"  包版本已变为 {ver}（旧备份 {backup_ver or '无'}），刷新备份")
    script = f"""
set -e
for n in app.asar ion-dist.asar; do
  if [ "{refresh}" = "1" ] || [ ! -f "{RES}/$n.zh-orig" ]; then cp -a "{RES}/$n" "{RES}/$n.zh-orig"; fi
done
install -o root -g root -m 644 "{BUILD}/app.asar" "{RES}/app.asar"
install -o root -g root -m 644 "{BUILD}/ion-dist.asar" "{RES}/ion-dist.asar"
echo "{ver}" > "{RES}/.zh-orig-version"
"""
    subprocess.run(["sudo", "bash", "-c", script], check=True)

    locale = RUNTIME_LOCALES[lang]
    for cfg_path in CONFIGS:
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text())
            cfg["locale"] = locale
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent="\t"))
            print(f"  已设置 {cfg_path}: locale={locale}")
    print("\n完成！重新打开 Claude Desktop 即为中文界面。")
    print("还原英文: ./install.sh --restore")


def uninstall() -> None:
    if os.geteuid() == 0:
        die("请以普通用户运行")
    quit_app()
    script = f"""
set -e
for n in app.asar ion-dist.asar; do
  if [ -f "{RES}/$n.zh-orig" ]; then
    install -o root -g root -m 644 "{RES}/$n.zh-orig" "{RES}/$n"
    rm -f "{RES}/$n.zh-orig"
    echo "  已还原 $n"
  fi
done
rm -f "{RES}/.zh-orig-version"
"""
    subprocess.run(["sudo", "bash", "-c", script], check=True)
    for cfg_path in CONFIGS:
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text())
            cfg["locale"] = "en-US"
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent="\t"))
    print("完成，请重新打开 Claude Desktop。")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "stage"
    lang = sys.argv[2] if len(sys.argv) > 2 else "zh-CN"
    if action == "stage":
        stage(lang)
    elif action == "install":
        install(lang)
    elif action == "uninstall":
        uninstall()
    else:
        print(__doc__)
        raise SystemExit(1)
