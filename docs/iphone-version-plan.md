# iPhone 版本路线图

生成日期：2026-04-21

## 产品结论

当前仓库先交付 `iPhone Safari / Home Screen PWA` 版本，而不是直接承诺原生 iOS App Store 版。

原因：

- 现有仓库主体是 Windows Tkinter MVP，技术栈无法直接迁到 iPhone。
- Apple 的 Family Controls / ManagedSettings / DeviceActivity 属于 Screen Time API 体系，原生深度拦截依赖 Apple 权限、Family Sharing 场景以及 Mac + Xcode 构建链。
- one sec 自己在 iOS 上也大量依赖 Shortcuts 自动化、Screen Time 权限和系统级 workaround，这说明 iPhone 端的“真拦截”并不是纯前端问题。

因此本阶段目标是：

1. 先把 `two_second` 做成一个 iPhone 上今天就能用的版本。
2. 保留 one sec 的核心价值：打开前先停一下，写下意图，再决定是否继续。
3. 把原生 iOS 深度拦截列为下一阶段单独项目。

## 调研结论

### one sec

- 核心胜点不是“硬锁机”，而是“冲动打开前的微阻力”。
- 官方研究页强调平均可减少 57% 的目标应用使用。
- iOS 方案仍然依赖 Shortcuts 自动化、打开/关闭动作和 Screen Time 权限。
- 官方教程明确提到自动化可能不触发、开机后约两分钟内不会触发、旧设备可能先看到目标 app 预览，这些都说明 iOS 平台本身存在系统约束。

### Jomo

- 强调 iPhone / iPad 上可拦应用与网站，可做 mindful breaks、strict mode、跨 iPhone/Mac 联动。
- 官方 App Store 文案明确写了它依赖 Apple 提供的 Screen Time API。
- 官方回复也直接承认 Apple Screen Time framework 有较重限制。

### Clearspace

- 偏极简和行为设计，强调 impulse opens、pause before open、挑战、问责和轻量习惯改造。
- 它的强项是把“先停一下”做得更日常、更轻。

### ScreenZen

- 主打免费、等待后再打开、日限额、时间表、锁模式。
- 产品定位更像“便宜且够用的全平台屏幕时间工具”。

### Roots

- 不只做拦截，还做 balance score、insights、streaks、challenge、limited unblocks。
- 更重视“行为数据 + 游戏化反馈”。

## 对 `two_second` 的启发

### 必须保留

- 打开前暂停
- 必填意图
- 明确的继续 / 取消二选一
- 本地日志与可回看记录
- 极低配置成本

### 当前 iPhone 版本先不承诺

- 系统级自动检测任意原生 app 打开
- iOS Screen Time Shield
- 不可绕过的严格防作弊
- App Store 可分发的原生 IPA

## 需求清单

### P0：这次直接落地

- iPhone Safari 可用，支持“添加到主屏幕”
- 预置常见分心目标，也支持自定义目标 URL
- 点击目标后进入 one sec 风格暂停页
- 倒计时结束前不能继续
- 继续前必须填写当前意图
- 继续后记录一次会话开始时间
- 用户返回后可手动结束会话并记录停留时长
- 首页可查看今日数据、最近日志、冷却状态
- 数据默认只保存在本地浏览器，不接云端

### P1：下一步可加

- iPhone Shortcuts 集成，减少手动打开 PWA 的成本
- 替代行为建议和反思记录
- 导入导出数据
- 更强的日预算、连续打开次数限制

### P2：原生 iOS 版本

- SwiftUI 原生壳
- FamilyControls / ManagedSettings / DeviceActivity
- Screen Time 权限申请与异常恢复
- TestFlight / App Store 分发
- 更严格的 anti-bypass 方案

## 设计蓝图

- visual thesis: 像一块放在掌心里的“冷静驾驶舱”，颜色克制但不冷淡，强调呼吸、留白和目标感。
- content plan: 今日状态区 -> 快速分心目标 -> 暂停拦截层 -> 会话与日志 -> iPhone 安装说明。
- interaction thesis: 呼吸圆环倒计时、从底部升起的拦截层、会话结束后的冷却反馈。

## 执行清单

- [x] 调研 one sec、Apple Screen Time API 与主要竞品
- [x] 选定当前交付形态为 iPhone PWA，而非直接承诺原生 iOS
- [x] 在仓库内创建独立的 iPhone Web/PWA 子应用
- [x] 实现意图拦截、日志、冷却与今日概览
- [x] 增加本地构建脚本与持续构建配置
- [x] 本地完成安装依赖、构建验证
- [x] 提交本次变更

## 参考来源

- Apple Developer Family Controls: https://developer.apple.com/help/glossary/family-controls/
- one sec 研究页: https://one-sec.app/research
- one sec 教程，自动化故障排查: https://tutorials.one-sec.app/en/articles/3262210
- one sec 教程，防止先看到目标 app 预览: https://tutorials.one-sec.app/en/articles/3312258
- one sec 博文，iOS 26.4 下锁定 Screen Time 设置: https://one-sec.app/blog/lock-screen-time-permission
- Jomo Features: https://jomo.so/features
- Jomo App Store: https://apps.apple.com/us/app/jomo-screen-time-blocker/id1609960918
- Clearspace: https://www.getclearspace.com/
- Clearspace App Store: https://apps.apple.com/us/app/clearspace-reduce-screen-time/id1572515807
- ScreenZen: https://screenzen.co/
- Roots Features: https://www.getroots.app/features
