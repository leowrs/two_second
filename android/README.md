# two_second Android

这是 `two_second` 的 Android 原生 MVP 子项目，路径在 `android/`。

## 当前已实现

### 管理界面

- Jetpack Compose Material 3 管理界面
- 已安装应用列表选择器
- 规则新增、编辑、删除、启用开关
- 可配置倒计时、冷却时间、提示标题、提示正文、按钮文案
- 可配置“放弃时返回桌面”
- 摘要统计与日志清空
- 摘要里展示总计、继续、放弃、记录时长、冲动打开次数
- 摘要里展示高频意图分类和高频目标应用

### 拦截行为

- AccessibilityService 监听前台应用切换
- 基于 `TYPE_ACCESSIBILITY_OVERLAY` 的拦截覆盖层
- 继续前要求先选择意图分类，再填写当前意图
- 继续后开始计时，离开该应用时写入停留时长
- 继续和放弃都会同时记录意图分类与自由文本
- 放弃时总会写日志；若规则开启“放弃时返回桌面”，则执行 HOME

### 存储

- 规则和日志保存在本地 DataStore Preferences
- 当前日志最多保留最近 200 条

## 前置要求

- Android 9+ 设备或模拟器（`minSdk = 28`）
- JDK 17
- Android SDK 36
- 使用仓库自带的 Gradle wrapper

## 打开方式

1. 用 Android Studio 打开 `android/` 目录。
2. 等待 Gradle Sync 完成。
3. 确认本机 JDK 为 17。
4. 连接手机或启动模拟器。
5. 运行 `app` 模块。

## 命令行构建与测试

在 `android/` 目录下执行：

构建调试 APK：

```powershell
.\gradlew.bat assembleDebug
```

单元测试：

```powershell
.\gradlew.bat testDebugUnitTest
```

输出 APK 在：

- `app\build\outputs\apk\debug\app-debug.apk`

## 首次使用

1. 安装并打开应用。
2. 点击“去开启无障碍服务”。
3. 在系统无障碍设置里启用 `two_second 焦点拦截服务`。
4. 回到应用，点击“添加规则”。
5. 从已安装应用里选一个，例如飞书、B 站或抖音。
6. 按需调整倒计时、冷却时间、提示文案，以及是否“放弃时返回桌面”。
7. 保存规则后，切到这个应用。
8. 应该看到全屏拦截层，并要求先选择一个分类，再填写当前意图。
9. 继续或放弃后，可以回到主界面查看冲动打开次数、高频分类、高频目标应用以及最近日志。

## 权限与系统限制

- 当前实现不需要单独申请 `SYSTEM_ALERT_WINDOW` 悬浮窗权限。
- 当前实现也没有额外的危险运行时权限。
- 覆盖层来自 AccessibilityService 的 `TYPE_ACCESSIBILITY_OVERLAY`。
- 前台切换检测依赖无障碍事件，不同 ROM 的稳定性可能不同。
- Android 普通应用不能像 Windows 版那样直接结束第三方进程，所以 Android 版的“放弃”只能记录日志，并按规则选择是否返回桌面。

## 数据与备份说明

- 当前规则和日志默认只保存在本地 DataStore。
- 但 manifest 目前启用了 `android:allowBackup="true"`，因此这些本地数据在部分设备/系统配置下可能参与系统备份与恢复。
- 如果你需要更严格的“仅本机、不进备份”语义，需要后续专门调整备份策略。
