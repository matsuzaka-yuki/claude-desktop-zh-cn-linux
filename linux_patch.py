#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Claude Desktop 中文补丁 —— Linux 适配版（适配 ion-dist.asar 布局，Claude 44.x）

背景：上游 javaht/claude-desktop-zh-cn（内置在 vendor/upstream）的 install_linux.sh 只支持旧的
`resources/ion-dist/` 目录布局与 `resources/en-US.json`；当前 CachyOS/官方 deb
（claude-desktop 4.4212.0 / Claude 44.9.3）把前端打包成 `ion-dist.asar`，桌面壳层
词库搬进 `app.asar` 的 `resources/i18n/`。本脚本复用上游的补丁逻辑
（patch_claude_zh_cn.py），自己做 asar 解包、重打包与安装。

子命令：
    stage   [zh-CN|zh-TW|zh-HK]   生成中文资源到 ./build/（无需 root）
    install [zh-CN|zh-TW|zh-HK]   备份并安装到系统目录（需要 sudo 密码）
    uninstall                     从备份还原英文原版
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("ZH_REPO", BASE / "vendor" / "upstream"))
sys.path.insert(0, str(REPO / "scripts"))
import patch_claude_zh_cn as p  # noqa: E402

RES = Path(os.environ.get("CLAUDE_RESOURCES", "/usr/lib/claude-desktop/resources"))
APP_DIR = RES.parent
BUILD = BASE / "build"
WORK_ROOT = Path(os.environ.get("ZH_WORK_ROOT", "/home/youxi/.cache/claude-zh-patch"))
CONFIGS = [
    Path.home() / ".config" / "Claude" / "config.json",
    Path.home() / ".config" / "Claude-3p" / "config.json",
]


def die(msg: str) -> None:
    raise SystemExit(f"错误: {msg}")


def sudo(*args: str) -> None:
    subprocess.run(["sudo", *args], check=True)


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


# ---------------------------------------------------------------- asar 重建
def rebuild_asar(src: Path, dest: Path, add: dict[str, bytes]) -> None:
    """按原 asar 的所有条目重建，只新增 *add* 的文件，保留 unpacked/executable 标记。"""
    data = src.read_bytes()
    header_size, _hs, header = p.read_asar_header(data, src)
    data_start = 8 + header_size

    contents: dict[str, bytes] = {}
    for relative, entry in p.walk_asar_entries(header):
        if entry.get("unpacked"):
            continue
        offset, size = int(entry["offset"]), int(entry["size"])
        if data_start + offset + size > len(data):
            die(f"原 asar 文件边界无效: {relative}")
        contents[relative] = data[data_start + offset : data_start + offset + size]
    contents.update(add)

    order: list[str] = []

    def walk(node: dict[str, Any], prefix: str) -> None:
        for name in sorted(node["files"]):
            child = node["files"][name]
            relative = f"{prefix}/{name}" if prefix else name
            if "files" in child:
                walk(child, relative)
            else:
                order.append(relative)

    for relative in add:  # 把新条目挂进 header 结构
        node = header
        parts = relative.split("/")
        for part in parts[:-1]:
            child = node["files"].setdefault(part, {"files": {}})
            if "files" not in child:
                die(f"asar 路径冲突: {relative}")
            node = child
        node["files"].setdefault(parts[-1], {"size": 0})

    walk(header, "")

    block = p.ASAR_INTEGRITY_BLOCK_SIZE
    offset = 0
    for relative in order:
        entry = p.asar_entry(header, relative)
        if entry is None:
            die(f"header 缺失条目: {relative}")
        if entry.get("unpacked"):
            continue
        blob = contents.get(relative)
        if blob is None:
            die(f"缺少条目数据: {relative}")
        entry["size"] = len(blob)
        entry["offset"] = str(offset)
        entry["integrity"] = {
            "algorithm": "SHA256",
            "hash": hashlib.sha256(blob).hexdigest(),
            "blockSize": block,
            "blocks": [
                hashlib.sha256(blob[i : i + block]).hexdigest()
                for i in range(0, len(blob), block)
            ]
            or [hashlib.sha256(b"").hexdigest()],
        }
        offset += len(blob)

    header_string = json.dumps(header, separators=(",", ":"), ensure_ascii=False)
    header_bytes = header_string.encode("utf-8")
    payload_size = p.align4(4 + len(header_bytes))
    tmp = dest.with_name(dest.name + ".tmp")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tmp.open("wb") as out:
        out.write(struct.pack("<II", 4, 4 + payload_size))
        out.write(struct.pack("<II", payload_size, len(header_bytes)))
        out.write(header_bytes)
        out.write(b"\x00" * (payload_size - 4 - len(header_bytes)))
        for relative in order:
            if relative in contents:
                out.write(contents[relative])
    os.replace(tmp, dest)
    unpacked_count = sum(1 for _r, e in p.walk_asar_entries(header) if e.get("unpacked"))
    print(f"  重建 {src.name}: {len(order)} 条目（新增 {len(add)}，保留 unpacked {unpacked_count}）")
    if unpacked_count:
        # 复制 unpacked 文件到新 asar 旁边，Electron 从 <name>.asar.unpacked 读取
        src_unpacked = Path(str(src) + ".unpacked")
        dst_unpacked = Path(str(dest) + ".unpacked")
        if src_unpacked.is_dir():
            shutil.rmtree(dst_unpacked, ignore_errors=True)
            shutil.copytree(src_unpacked, dst_unpacked)


def shell_catalog(lang: str) -> bytes | None:
    """壳层（原生菜单/托盘）词库：优先用同版本官方 zh-Hans 词库。"""
    src = RES / "app.asar"
    data = src.read_bytes()
    hs, _h, header = p.read_asar_header(data, src)
    for candidate in ("resources/i18n/zh-Hans.json", "resources/i18n/zh-Hant.json"):
        blob = p.read_asar_entry(data, hs, header, candidate)
        if blob:
            print(f"  壳层词库来源: app.asar 内 {candidate}（官方同版本）")
            return blob
    own = REPO / "resources" / f"desktop-{lang}.json"
    if own.exists():
        print(f"  壳层词库来源: {own}")
        return own.read_bytes()
    return None


LANG_LABELS = {
    "zh-CN": ("Simplified Chinese (China)", "简体中文 (中国)"),
    "zh-TW": ("Traditional Chinese (Taiwan)", "繁體中文（台灣）"),
    "zh-HK": ("Traditional Chinese (Hong Kong)", "繁體中文（香港）"),
}


def extend_language_support(app: Path, lang: str) -> None:
    """新版语言白名单拆进多个 shared chunk，上游只改第一处，这里全量补齐。

    漏改的 normalizeLocale 会把 locale 校验回 en-US，界面就只剩硬编码文案是中文。
    """
    assets = p.find_frontend_assets_dir(app)
    if assets is None:
        die("未找到前端 assets 目录")
    replacement = f'{p.BASE_LANGUAGE_LIST},"{lang}"]'
    name, local = LANG_LABELS[lang]
    label = f',"{lang}":{{name:"{name}",localName:"{local}"}}'
    lists = labels = 0
    ion_dist = assets if (assets / "index.html").is_file() else assets.parents[1]
    targets = sorted(assets.glob("*.js")) + sorted(ion_dist.glob("*.html"))
    for path in targets:
        text = path.read_text(encoding="utf-8")
        new, n = p.LANG_LIST_RE.subn(replacement, text)
        lists += n
        if f'"{lang}":{{name:"' not in new:
            new, m = re.subn(
                r'"id-ID":\{name:"[^"]*",localName:"[^"]*"\}',
                lambda mo: mo.group(0) + label,
                new,
            )
            labels += m
        if new != text:
            path.write_text(new, encoding="utf-8")
    print(f"  语言白名单补 {lists} 处，语言名补 {labels} 处")
    if not lists:
        die("语言白名单一处都没匹配到，前端结构可能又变了")


# ---------------------------------------------------------------- 构建
def build(lang: str, out_dir: Path) -> None:
    """把中文资源构建到 *out_dir*（不写系统目录）。"""
    if lang not in ("zh-CN", "zh-TW", "zh-HK"):
        die(f"不支持的语言: {lang}")
    for name in ("app.asar", "ion-dist.asar"):
        if not (RES / name).is_file():
            die(f"未找到 {RES / name}")

    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"zh-patch-{lang}-", dir=WORK_ROOT))
    fake_res = work / "Claude.app/Contents/Resources"
    fake_res.mkdir(parents=True)

    print(f"[1/4] 复制原始 asar 到工作区 {work}")
    shutil.copy2(RES / "ion-dist.asar", fake_res / "ion-dist.asar")
    shutil.copy2(RES / "app.asar", fake_res / "app.asar")
    if (RES / "app.asar.unpacked").is_dir():
        shutil.copytree(RES / "app.asar.unpacked", fake_res / "app.asar.unpacked")
    if (RES / "ion-dist.asar.unpacked").is_dir():
        shutil.copytree(RES / "ion-dist.asar.unpacked", fake_res / "ion-dist.asar.unpacked")

    # Linux 版 Electron 不校验 ElectronAsarIntegrity 字典
    p.update_electron_asar_integrity = lambda *a, **k: None

    print("[2/4] 前端汉化（语言白名单 / 硬编码文案 / 斜杠菜单 / 词库）")
    app = work / "Claude.app"
    target = p.prepare_frontend_target(app)
    p.patch_language_whitelist(app, lang)
    extend_language_support(app, lang)
    p.patch_hardcoded_frontend_strings(app, lang)
    try:
        p.patch_slash_command_menu(app, lang)
    except SystemExit as exc:  # 锚点不匹配时跳过，不影响其他汉化
        print(f"  跳过斜杠菜单汉化: {exc}")
    p.patch_language_display_names(app)
    p.merge_frontend_locale(app, lang)
    p.install_dynamic_locale(app, lang)
    p.install_statsig_locale(app, lang)

    print("[3/4] 重打包 ion-dist.asar")
    p.finalize_frontend_target(app, target)

    print("[4/4] 重打包 app.asar（注入壳层词库）")
    catalog = shell_catalog(lang)
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(fake_res / "ion-dist.asar", out_dir / "ion-dist.asar")
    if catalog is None:
        print("  未找到壳层词库，跳过（原生菜单可能仍为英文）")
        shutil.copy2(fake_res / "app.asar", out_dir / "app.asar")
    else:
        rebuild_asar(fake_res / "app.asar", out_dir / "app.asar",
                     {f"resources/i18n/{lang}.json": catalog})

    # 结构自检：条目只增不减、i18n 词库存在
    for name, must in (("ion-dist.asar", [f"i18n/{lang}.json", f"i18n/dynamic/{lang}.json"]),
                       ("app.asar", [f"resources/i18n/{lang}.json"])):
        new = out_dir / name
        data = new.read_bytes()
        hs, _s, header = p.read_asar_header(data, new)
        paths = {r for r, _e in p.walk_asar_entries(header)}
        missing = [m for m in must if m not in paths]
        if missing:
            die(f"{name} 结构自检失败，缺少 {missing}")
        print(f"  {name}: {len(paths)} 条目，大小 {new.stat().st_size / 1048576:.0f} MB ✓")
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

    for cfg_path in CONFIGS:
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text())
            cfg["locale"] = lang
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent="\t"))
            print(f"  已设置 {cfg_path}: locale={lang}")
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
