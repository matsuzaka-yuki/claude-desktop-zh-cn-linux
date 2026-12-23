# Claude Desktop 中文补丁 · Linux（自用版）

给自己的 Linux 机器（CachyOS / Arch，`claude-desktop` 包）用的 Claude Desktop 汉化补丁。

词库与补丁逻辑来自 [javaht/claude-desktop-zh-cn](https://github.com/javaht/claude-desktop-zh-cn)（已整份内置在
`vendor/upstream/`，见其中的 `UPSTREAM.txt` 记录来源 commit）。

## 为什么要单独维护这一版

上游 `install-linux.sh` 只认旧布局：

| 上游假设 | 现在的实际情况 |
| --- | --- |
| `resources/ion-dist/`（未打包目录） | `resources/ion-dist.asar`（4.29+ 起前端整体打包） |
| `resources/en-US.json`（壳层词库散文件） | `app.asar` 内的 `resources/i18n/en-US.json` |
| 靠改 `app.asar` 注入在线页面 DOM 汉化 | 上游已放弃该做法，删掉了相关函数，Linux 脚本因此失效 |

所以本仓库直接用上游的 `patch_claude_zh_cn.py`（macOS 侧逻辑，已支持 `ion-dist.asar` 的解包/重打包），
自己实现 Linux 适配：解包 → 打补丁 → 重打包 → 装回系统目录。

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
| `resources/ion-dist.asar` | 前端语言白名单加入 `zh-CN`（含 shared chunk 与 `index.html` 内联脚本共 5 处）；`Intl.DisplayNames` 语言名补丁；525 个前端 bundle 的硬编码文案（2865 处）；斜杠菜单「英文命令 + 中文说明」；新增 `i18n/zh-CN.json`（31040 条翻译 + 30844 条回落英文，与当前版本 `en-US.json` 逐 key 合并）、`i18n/dynamic/zh-CN.json` |
| `resources/app.asar` | 新增 `resources/i18n/zh-CN.json`（2466 条，内容取**同版本官方** `resources/i18n/zh-Hans.json`），供主进程原生菜单/托盘取词 |
| `~/.config/Claude/config.json`、`~/.config/Claude-3p/config.json` | `"locale": "zh-CN"` |

安全性约定：

- `app.asar` 是主进程包，重打包时逐个条目保字节复制，只新增一个文件；`unpacked` / `executable`
  标记全部保留（3 个 unpacked、3 个 executable），构建后自检条目数与文件大小。
- 未修改的 asar 条目字节级一致；`en-US.json` 保持英文（不覆盖），随时可切回英文。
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
| 包版本 | `claude-desktop 19.39161.7-1`（CachyOS 仓库，源自官方 deb） |
| 应用版本 | `19.39161.7`（`app.asar` 内 `package.json`） |
| 平台 | CachyOS（Arch 系），Wayland / niri |
| 结果 | 前端 31040 条翻译（30844 条回落英文）、525 个 bundle 共 2865 处硬编码文案、壳层词库取自同版本官方 `zh-Hans`（2466 条） |

45.x 起语言白名单被拆成多份（assets 里的 shared chunk，以及 `ion-dist/index.html` 内联脚本），
只补一份会被 `normalizeLocale` 判非法并回退 `en-US`（表现为硬编码文案是中文、其余全英文、
语言菜单里没有中文）。`extend_language_support()` 会把这些文件和语言名一起补齐，匹配不到直接报错。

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

若 Claude 再次改前端结构导致锚点失效，`stage` 会直接报错（`未找到语言白名单` / 重打包结构校验失败）；
斜杠菜单锚点不匹配时只会 `WARNING` 跳过，不影响其余汉化。

## 目录

```
install.sh           一键入口
linux_patch.py       Linux 适配脚本（解包/补丁/重打包/安装/还原）
vendor/upstream/     内置上游补丁逻辑与中文词库（含来源 commit）
build/               构建产物（已 gitignore，可由 stage 重新生成）
```

## 致谢与许可

补丁逻辑与中文词库版权归 [javaht/claude-desktop-zh-cn](https://github.com/javaht/claude-desktop-zh-cn)
项目及其贡献者，遵循其 LICENSE（见 `vendor/upstream/LICENSE`）。本仓库仅做 Linux 布局适配与打包脚本，
自用为主。
