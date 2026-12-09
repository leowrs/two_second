# two_second

> **Cross-Platform Mindful App-Intervention System (Windows Desktop · Android Native · iOS/PWA)**

`two_second` is a cross-platform focus and digital-wellbeing application inspired by *one sec*. Rather than acting as a rigid device blocker, it introduces a deliberate pause before opening distracting apps—requiring a countdown, structured intention selection, and optional post-session reflection across desktop and mobile platforms.

## Overview & Architecture

- **Windows Desktop (`src/`, Python 3.13 + Tkinter):** Rule-based foreground window monitoring with focus-jitter filtering, progressive wait timers, structured intention logging, session duration tracking, atomic JSON/JSONL persistence (`config.json`, `trigger_state.json`, `interventions.jsonl`, `diagnostics.jsonl`), analytics dashboard, and PyInstaller packaging. Verified by automated unit tests (`pytest` / `unittest`) and live foreground verification scripts.
- **Android Native (`android/`, Kotlin + Jetpack Compose + Material 3):** Foreground app detection via `AccessibilityService`, system overlay intervention (`TYPE_ACCESSIBILITY_OVERLAY`), DataStore persistence, and unit tests.
- **iOS / Web (`iphone-web/`, TypeScript + Vite + Capacitor):** Home Screen PWA and Capacitor iOS shell for URL/web entry pauses.

### Quick Verification (Windows / Python)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pytest -q
```

---

## 中文说明

`two_second` 是一个受 one sec 启发的“先停两秒”项目仓库，目前同时包含：

- Windows 桌面 MVP
- Android 原生 MVP
- iPhone Web / Home Screen PWA
- 可在 Xcode 中打开的 Capacitor iOS Shell

当前仓库的核心目标不是做一套不可绕过的系统级锁机方案，而是把“打开前先停一下、写下意图、再决定是否继续”的行为设计，落到各个平台上可运行的最小可用版本。

## 项目文档

- 产品调研：[docs/competitive-analysis.md](docs/competitive-analysis.md)
- Windows 方案与现状：[docs/windows-mvp-plan.md](docs/windows-mvp-plan.md)
- iPhone 路线图：[docs/iphone-version-plan.md](docs/iphone-version-plan.md)
- Android 子项目说明：[android/README.md](android/README.md)
- iPhone Web / iOS Shell 说明：[iphone-web/README.md](iphone-web/README.md)

## Windows Desktop MVP 已实现

- 基于 Tkinter 的 Windows 桌面控制面板
- 按规则匹配指定可执行文件
- 当受控应用稳定切到前台时弹出全屏拦截层，短暂的空前台或焦点抖动会被过滤
- 倒计时结束前不能继续；同一规则当天反复触发时会逐步增加等待时间
- 继续或放弃前都要先选择结构化意图类别；继续前还要写下具体意图，弹窗提供快捷意图按钮
- 继续后开始记录该应用保持前台状态的时长
- 长时间停留时可按规则再次提醒，结束后可做一次“完成/跑偏/没必要打开”的复盘
- 规则支持冷却时间、每日上限、临时放行时长、生效时段和放弃时关闭目标进程
- 放弃时立即写日志，并可按规则选择是否关闭目标进程
- `config.json`、`trigger_state.json`、`interventions.jsonl`、`diagnostics.jsonl` 持久化
- 活动记录页显示今日/总计、冲动打开次数、平衡分、Top 类别、Top 目标应用、目标效果和高风险时段
- 自动化冒烟测试、实时前台验证脚本、PyInstaller 便携打包脚本

## Windows 快速开始

前置要求：

- Windows 10/11
- Python 3.13+

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
two-second --data-dir .\.two_second_data
```

如果你希望把配置和日志留在仓库内，继续使用 `--data-dir .\.two_second_data` 即可；否则默认会写到 `%APPDATA%\TwoSecond`。

## Windows 数据目录

`--data-dir` 指向的目录下会生成：

- `config.json`：规则配置
- `trigger_state.json`：当天触发次数状态，用于渐进等待时间和每日上限
- `interventions.jsonl`：放弃/继续/停留时长日志
- `diagnostics.jsonl`：运行诊断事件，实时验证失败时优先查看

`config.json` 和 `trigger_state.json` 会先写入同目录临时文件，再替换正式文件；如果写入中断，旧文件会保留，避免下次启动时因为半截 JSON 丢失规则或触发次数状态。

## 打包成 Windows 应用

先安装构建依赖：

```powershell
python -m pip install -e .[build]
```

再执行：

```powershell
python scripts\build_windows_app.py
```

构建完成后默认产出：

- `dist\two_second.exe`
- `dist\two_second-windows-v0.1.0.zip`

如果只想生成单文件 exe：

```powershell
python scripts\build_windows_app.py --no-zip
```

## Windows 验证

先完成上面的可编辑安装，再执行下面这些验证命令。

单元测试：

```powershell
python -m unittest discover -s tests -v
```

无界面冒烟测试：

```powershell
python scripts\run_smoke_test.py
```

这个脚本会在引擎层模拟一次完整前台会话，验证结构化意图类别和文字意图是否保留，以及离开应用时是否正确写入停留时长。

实时前台验证：

```powershell
python scripts\verify_live_rule.py --window-title "飞书" --process-name Feishu.exe --process-path D:\Feishu\app\Feishu.exe --decision continue --category "回复消息" --intention "回复一条紧急消息" --stay-seconds 2.5
```

说明：

- 这个脚本会优先通过仓库里的 `.venv\Scripts\python.exe` 启动 `two_second`；如果没有创建虚拟环境，会回退到当前运行脚本的 Python。
- 建议先跑完“快速开始”里的虚拟环境和 `pip install -e .`，这样实时验证使用的依赖环境最明确。
- 它会激活目标窗口、自动选择结构化意图类别、自动填写意图、切走目标窗口，并检查日志与诊断事件是否同时出现。

## 建议的首次手动演示

1. 启动 Windows 桌面应用。
2. 为 `notepad.exe` 添加一条规则。
3. 保持默认的 8 秒倒计时，并启用“放弃时关闭应用”。
4. 启动记事本或把记事本切到前台。
5. 弹窗应出现，并要求先选择意图类别。
6. 选择类别，输入或点击快捷按钮填入具体意图，倒计时结束后选择继续，再切到别的窗口。
7. “活动记录”页签中应看到这次类别、意图、复盘结果和对应的前台停留时长，以及上方的类别/目标/风险时段汇总。

## Android 版本

`android/` 是独立的 Android 原生子项目，当前路线是：

- 管理界面用 Jetpack Compose Material 3
- 检测与拦截依赖 AccessibilityService
- 拦截层使用 `TYPE_ACCESSIBILITY_OVERLAY`
- 规则与日志用 DataStore 持久化
- 可通过 `android\gradlew.bat assembleDebug` 生成调试 APK

Android 的 AccessibilityService、`TYPE_ACCESSIBILITY_OVERLAY`、返回桌面动作以及包名级系统窗口过滤是 Android 专属实现；Windows 端只迁移等价的行为目标，例如前台稳定确认、意图快捷输入、再次提醒、每日限制和本地分析，不照搬 Android 权限或包名机制。

详细说明见 [android/README.md](android/README.md)。

## iPhone 版本

`iphone-web/` 当前同时覆盖两种交付形态：

- Home Screen PWA
- 可在 Xcode 中打开的 Capacitor iOS Shell

当前 iPhone 版仍是“URL / 网站入口先暂停，再决定是否打开”的路线，不是已经接好 Screen Time API 的原生深度拦截器。详细说明见 [iphone-web/README.md](iphone-web/README.md) 和 [docs/iphone-version-plan.md](docs/iphone-version-plan.md)。
