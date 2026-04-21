# one sec-style competitor analysis

Re-verified on 2026-04-22 against official product pages.

## Snapshot

这个市场现在仍然明显分成两类产品：

1. friction-first：在打开前插入一点点阻力，目标是改变习惯。
2. lock-first：尽量严厉地阻断应用、网站或整段使用时间。

如果 `two_second` 想在 Windows 上更像 one sec，正确位置仍然不是“做最硬的锁”，而是“让 Windows 上的分心入口在打开前多一道有意图的决定”。

## Competitor matrix

| Product | Core mechanic | Current platform story | Pricing signal | Strength | Weakness for our target |
| --- | --- | --- | --- | --- | --- |
| [one sec](https://one-sec.app/) | 在应用或网站打开前插入暂停、呼吸、提示、再决定与可选阻断 | iOS、Android、浏览器扩展；Windows 原生桌面不是主战场 | 免费先试 1 个目标，Pro 再解锁更多能力，含订阅/终身 | 研究背书最强，产品叙事非常一致 | Windows 本地桌面触发不是它最强的原生表面 |
| [Jomo](https://jomo.so/features) | Sessions、limits、breaks、strict mode、reports | iPhone 和 Mac 已可用；Android / Windows 仍在 “coming soon” | 免费层 + 年费 + 终身 + 学生价 | 规则体系很完整，和 one sec 的“intentional unlock”比较接近 | Windows 仍未真正落地，桌面空档还在 |
| [Opal](https://www.opal.so/pricing) | Focus sessions、app limits、hard locks、mindful open | iPhone、Mac、Android | 免费 + Pro 月付 / 年付 / 终身 | 品牌和设计完成度很高 | 更偏“高级专注 OS”，不是最轻的 Windows 打开前阻力 |
| [Freedom](https://freedom.to/) | 跨设备 blocking sessions、计划、locked mode、同步 | Mac、Windows、iOS、Android、Chromebook | 免费层 + Premium + Forever 终身 | 跨设备与计划能力非常强 | 心智模型是 block/sync，不是 micro-intervention |
| [Cold Turkey](https://getcoldturkey.com/pricing/) | 很难绕过的桌面网站/应用阻断 | Windows、macOS | 免费基础版 + Pro 一次性购买 | Windows 桌面可信度强，执行非常硬 | 太偏强制封锁，不像 one sec 的轻阻力 |
| [ScreenZen](https://screenzen.co/) | 打开前等待、限制打开次数、应用与网站限制 | iPhone、Android | 免费 | 仍然是 one sec 之外最接近“先暂停再打开”的路线之一 | 桌面原生故事较弱，Windows 优势不明显 |

## What one sec is actually winning on

### 1. Product story

one sec 卖的不是“自律”，而是“在冲动打开前，先停一下”。这个表达在官网、FAQ、研究页上仍然一致：让用户在自动动作发生时，再做一次选择。

### 2. Research credibility

它目前最强的差异化依旧不是动画，而是研究背书。官方研究页仍把“平均减少 57% 的目标应用使用”作为核心证据，这是很多同类产品没有的护城河。

### 3. Pricing shape

它继续保持“先免费验证 1 个目标是否对你有效，再升级 Pro”的路径。这种定价结构对行为类产品很强，因为用户会先体验到价值，再决定是否付费。

## Windows opportunity

Windows 上的机会仍然成立，而且比之前更清晰：

- 抢占“受控应用刚切到前台”这个时刻
- 安装与配置比 Cold Turkey / Freedom 更轻
- 体验比强阻断工具温和，但比纯提醒或浏览器插件更直接
- 从单机、本地、per-executable friction 开始，再考虑更硬的能力

这个机会还成立的原因是：

- Jomo 仍未正式交付 Windows
- one sec 的主优势仍然不在 Windows 原生桌面
- Cold Turkey 与 Freedom 证明了 Windows 用户愿意安装本地代理，但它们优化的是阻断，不是行为学意义上的“微阻力”

## Product implications for `two_second`

### We should copy

- 在打开前或切到前台时触发
- 强制进行一次明确的第二次决定
- 支持每个目标独立的等待时间、冷却时间与文案
- 记录干预结果，让用户回看模式

### We should not copy first

- 全平台同步
- 团队计费
- 浏览器扩展生态
- 大量内容化或教练式系统
- 极端 anti-bypass 强化

## Recommended MVP position

`two_second` 在当前阶段最合理的定位仍然是：

> A Windows-native launch/foreground friction app that makes distracting desktop apps intentional before they steal attention.

更准确地说，是“以 Windows 前台切换触发为主的桌面微阻力工具”。

这给当前仓库一个仍然成立、而且比较防守型的首发位置：

- 比移动优先的 habit apps 更懂 Windows 本地桌面
- 比强阻断套件上手更快
- 比 Freedom / Cold Turkey 更接近 one sec 的行为设计逻辑
