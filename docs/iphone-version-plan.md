# iPhone 版本路线图

生成日期：2026-04-22

## 产品结论

当前仓库已经不是“只有 iPhone Safari / Home Screen PWA”，而是已经交付了两层形态：

1. 可直接安装到主屏幕的 iPhone Web / PWA
2. 可在 Xcode 中打开和调试的 Capacitor iOS Shell

但它仍然不是基于 Screen Time API 的原生深度拦截版。

更准确地说，当前 iPhone 方案是：

- 已交付：URL / 网站入口的暂停式干预
- 已交付：结构化意图分类、冲动打开统计、高频类别 / 目标站点分析
- 已交付：面向 Xcode 调试和后续原生接入的 iOS 壳
- 未交付：任意原生 App 打开拦截、FamilyControls / ManagedSettings / DeviceActivity 深度集成

## 为什么这样划分

- 当前仓库主体是 `iphone-web/`，目标入口仍然是 URL，而不是任意原生 App bundle。
- Capacitor 壳的价值，是让这套前端可以在 Xcode 中运行、打断点、调 WebView 行为，并为后续原生桥接留入口。
- Apple 的 Family Controls / ManagedSettings / DeviceActivity 仍然属于另一条更重的工程路线，涉及 entitlement、授权流、原生扩展和 Mac + Xcode 构建链。

## 当前已交付能力

- iPhone Safari 可用，支持 “Add to Home Screen”
- 预置常见分心目标，也支持自定义 URL
- 点击目标后先进入暂停层，而不是直接打开
- 倒计时结束前不能继续
- 继续前必须先选结构化类别，并填写当前意图
- 结构化类别当前包括：回复消息、处理工作、查资料、看通知、随便看看、无聊/拖延
- 继续后开始一段本地会话，并把类别同步写入 active session
- 返回应用后可手动结束会话并写入停留时长
- 首页可查看摘要、最近日志、冷却状态
- 活动区可查看冲动打开次数、高频类别、高频目标站点
- 旧的本地日志即使没有类别字段，也会回退显示为“未分类”
- 数据默认保存在本地浏览器 / WebView 存储
- 已提供 Capacitor iOS 原生壳与 Xcode 打开流程

## 当前明确边界

当前版本先把 one sec 的“pause before open”搬到 iPhone 可交付范围内，但边界要写清楚：

- 当前目标是网站 / URL，不是任意原生 App
- 当前打开动作通过浏览器或 Capacitor Browser 发起
- 当前没有 Screen Time API 授权流
- 当前没有原生 App Shield / family controls blocking
- 当前没有 App Store-ready 的深度拦截能力承诺

## 调研结论

### one sec

- 仍然是“打开前微阻力”这条路线上最强的产品
- 官方研究页继续强调平均减少 57% 的目标应用使用
- iOS 方案仍然依赖系统自动化和 Screen Time 体系，说明“真拦截”不是纯前端问题

### Jomo

- 仍然是 iPhone / Mac 上功能非常完整的一类产品
- 强调 limits、strict mode、breaks、reports 和 intentional unlock
- 它的深层能力依然建立在 Apple Screen Time 能力之上

### ScreenZen

- 继续把“等待后再打开”和“限制打开次数”做得很轻
- 免费策略仍然有吸引力
- 更像低门槛的 mindful friction 工具

### Roots

- 不只做拦截，还强化了 balance score、streaks、insights、limited unblocks 和挑战
- 它说明这条赛道的后续空间不只是 block，也包括反馈系统和习惯塑形

## 对 `two_second` 的启发

### 必须保留

- 打开前暂停
- 必填意图
- 结构化分类
- 明确的继续 / 取消二选一
- 本地日志与可回看记录
- 极低配置成本

### 当前先不承诺

- 任意原生 App 自动拦截
- iOS Screen Time Shield
- 不可绕过的 anti-bypass
- App Store 可分发的深度原生拦截版

## 路线图

### P0：当前仓库已经交付

- Home Screen PWA
- 自定义目标 URL
- 暂停拦截层
- 结构化意图类别与日志持久化
- 冲动打开次数、高频类别、高频目标站点分析
- 本地日志、冷却、会话结束
- Capacitor iOS Shell
- Xcode 打开和同步流程

### P1：下一步可加

- 更顺手的目标入口管理
- 导入导出数据
- 更强的会话总结与反思
- 更明显的冷却与复发反馈
- 更清晰的壳内原生桥接点

### P2：原生 iOS 深度拦截版本

- SwiftUI 原生能力补齐
- FamilyControls / ManagedSettings / DeviceActivity
- Screen Time 权限申请、异常恢复与 entitlement 流程
- 原生扩展、测试设备与分发链路
- 更严格的 anti-bypass 方案

## 当前仓库层面的交付判断

- `iphone-web/` 已经不只是概念原型，而是可构建、可运行、可在 Xcode 中打开的子项目
- 当前 CI 只验证 Web 构建链，不代表原生 iOS 壳已经完成自动化验证
- 所以在产品表达上，应当写成 “PWA + debug-oriented iOS shell 已交付；Screen Time-native iOS app 仍是下一阶段”

## 参考来源

- Apple Developer Family Controls: https://developer.apple.com/help/glossary/family-controls/
- Apple Managed Settings / Device Activity 关系说明: https://developer.apple.com/documentation/managedsettings/connectionwithframeworks
- one sec 研究页: https://one-sec.app/research
- one sec FAQ: https://one-sec.app/
- Jomo Features: https://jomo.so/features
- Jomo Pricing: https://jomo.so/pricing
- ScreenZen: https://screenzen.co/
- Roots Features: https://www.getroots.app/features
