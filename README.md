# Claude Desktop 中文补丁 · Linux（自用版）

给自己的 Linux 机器（CachyOS / Arch，`claude-desktop` 包）用的 Claude Desktop 汉化补丁。

词库与补丁逻辑来自 [javaht/claude-desktop-zh-cn](https://github.com/javaht/claude-desktop-zh-cn)（已整份内置在
`vendor/upstream/`，见其中的 `UPSTREAM.txt` 记录来源 commit）。

## 为什么还要单独维护这一版

上游现在已自带 `scripts/patch_linux_asar.py` 与 `scripts/install_linux.sh`，本仓库在上游基础上保留自己的
`stage / install / uninstall` 流程和 `resources/*.zh-orig` 备份位置，方便直接装进 CachyOS 的
`/usr/lib/claude-desktop/resources`。`linux_patch.py` 只调用上游的 `patch_linux_asar.patch()`（前端）
和 `patch_desktop_shell_asar()`（壳层词库），不再自己维护补丁逻辑。

## 用法

```bash
./install.sh              # 安装简体中文（提示输入一次 sudo 密码）
./install.sh zh-TW        # 繁體中文（台灣）
./install.sh zh-HK        # 繁體中文（香港）
./install.sh --restore    # 还原英文原版
```

装完打开 Claude Desktop 即为中文；若没切换，左下角账号菜单 → Language → 简体中文。

## 安装做了什么

| 目标文件 | 改动 |
| --- | --- |
| `resources/ion-dist.asar` | 前端语言白名单与 `index.html` 注册 `zh-Hans`（3 处 + 默认语言脚本）；`Intl.DisplayNames` 语言名补丁；`i18n/zh-Hans.json`（74646 条）与仅存在于 JS 的 1943 条词条；`i18n/frame-shell/zh-Hans.json`（3610 条）、`i18n/dynamic/zh-Hans.json`（42 条）；443 个 bundle 共 2583 处硬编码文案；斜杠菜单「英文命令 + 中文说明」；英文界面反向还原层与动态补译层 |
| `resources/app.asar` | 在官方 `resources/i18n/zh-Hans.json` 基础上补全 21 条壳层词条与 6010 条独立窗口词条，供主进程原生菜单/托盘取词 |
| `~/.config/Claude/config.json`、`~/.config/Claude-3p/config.json` | `"locale": "zh-Hans"` |

安全性约定：

- `app.asar` 只追加/更新 `zh-Hans` 词表条目，其余条目原样保留；未修改的 asar 条目字节级一致；
  `en-US.json` 保持英文（不覆盖），随时可切回英文。
- Linux 版 Electron 不校验 `ElectronAsarIntegrity`，因此不需要像 macOS 那样同步 hash。

## 备份、升级与还原

- 原始文件备份：`resources/app.asar.zh-orig`、`resources/ion-dist.asar.zh-orig`；版本号记在
  `resources/.zh-orig-version`。
- `pacman -Syu` 升级 `claude-desktop` 会覆盖补丁（界面回英文），**重新运行 `./install.sh` 即可**：
  脚本永远基于当前系统的 asar 重新构建，不会把旧版本文件装回去。
- `./install.sh --restore` 从备份还原英文并删除备份。

## 已验证环境

| 项 | 值 |
| --- | --- |
| 包版本 | `claude-desktop 20.3155.1-1`（CachyOS 仓库，源自官方 deb） |
| 应用版本 | `20.3155.1`（`app.asar` 内 `package.json`） |
| 平台 | CachyOS（Arch 系），Wayland / niri |
| 结果 | 前端 74646 条翻译 + 1943 条 JS-only 词条、443 个 bundle 共 2583 处硬编码文案、frame-shell 3610 条、dynamic 42 条、壳层补全 21 + 6010 条 |

19.56994+ 起前端不再随包附带 `i18n/en-US.json`，运行时语言代码改为 `zh-Hans` / `zh-Hant`，
上游已适配；`linux_patch.py` 直接沿用，只把 locale 写进两个 Claude 配置目录。

## 维护

```bash
python3 linux_patch.py stage   [zh-CN]   # 只构建到 build/，不动系统文件（无需 sudo）
python3 linux_patch.py install [zh-CN]   # 构建 + 备份 + 安装
python3 linux_patch.py uninstall         # 还原
```

更新上游词库（Claude 大版本更新、上游补词后）：

```bash
tmp=$(mktemp -d) && git clone --depth 1 https://github.com/javaht/claude-desktop-zh-cn "$tmp"
cp -a "$tmp/scripts" "$tmp/resources" vendor/upstream/
cp -a "$tmp/LICENSE" vendor/upstream/ && cp -a "$tmp/README.md" vendor/upstream/README-upstream.md
( cd "$tmp" && git rev-parse HEAD ) > /tmp/upst && sed -i "s/^commit: .*/commit: $(cat /tmp/upst)/" vendor/upstream/UPSTREAM.txt
```

若 Claude 再次改前端结构导致锚点失效，`stage` 会直接报错（未注册语言白名单 / 重打包结构校验失败）；
斜杠菜单锚点不匹配时只会 `WARNING` 跳过，不影响其余汉化。

## 目录

```
install.sh           一键入口
linux_patch.py       Linux 入口（调用上游前端/壳层补丁 + 备份/安装/还原）
vendor/upstream/     内置上游补丁逻辑与中文词库（含来源 commit）
build/               构建产物（已 gitignore，可由 stage 重新生成）
```

## 致谢与许可

补丁逻辑与中文词库版权归 [javaht/claude-desktop-zh-cn](https://github.com/javaht/claude-desktop-zh-cn)
项目及其贡献者，遵循其 LICENSE（见 `vendor/upstream/LICENSE`）。本仓库仅做 Linux 布局适配与打包脚本，
自用为主。
