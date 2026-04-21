# two_second iPhone Web / iOS Shell

这个子项目现在同时覆盖两种运行形态：

- Home Screen PWA
- 可在 Xcode 中打开的 Capacitor iOS Shell

目标不是立即做成完整的 Screen Time 原生拦截器，而是先把 one sec 风格的暂停式体验做成：

- iPhone 今天就能用的 Web / PWA 版本
- 后续能继续接原生能力的 iOS 壳

## 当前边界

当前版本要写清楚的边界是：

- 当前目标是网站 / URL，不是任意原生 App
- 当前“打开目标”是通过浏览器或 Capacitor Browser 完成
- 当前没有原生 App 打开拦截
- 当前没有接入 FamilyControls / ManagedSettings / DeviceActivity
- 当前不是已经完成 App Store 深度拦截分发的原生版本

## 当前目录里的关键文件

- `src/`：iPhone 前端界面、暂停层、会话与日志逻辑
- `vite.config.ts`：PWA manifest 与构建配置
- `capacitor.config.ts`：Capacitor 原生壳配置
- `ios/`：已提交到仓库的 Xcode 工程
- `package.json`：Bun / Vite / Capacitor 脚本入口
- `bun.lock`：锁定依赖版本，CI 使用 `--frozen-lockfile`

## 前置要求

- Bun 1.x
- Xcode
- 如果要打开 iOS 壳，需要能在 macOS 上运行 Xcode

说明：

- 当前原生依赖路径是 Swift Package Manager，不是 CocoaPods。
- 仓库里已经包含 `ios/App/CapApp-SPM/Package.swift`。
- 因此在当前这份仓库里，CocoaPods 不是常规必需项。

## 常规开发流程

这个仓库已经提交了 `ios/` 工程，所以大多数情况下不需要重新 `ios:add`。

常规流程：

```bash
cd iphone-web
bun install
bun run ios:sync
bun run ios:open
```

含义：

- `bun install`：安装并锁定 Web 端依赖
- `bun run ios:sync`：先执行 `bun run build`，再把 `dist/` 同步进 iOS 工程
- `bun run ios:open`：直接打开 Xcode

## 首次生成或重建 iOS 壳

只有在下面这些情况，才需要重新执行 `ios:add`：

- 你把 `ios/` 目录删掉了
- 你想从零重建 Capacitor iOS 工程
- 你需要在生成前改新的 bundle id

示例：

```bash
cd iphone-web
CAP_APP_ID=com.yourname.twosecond bun run ios:add
```

## 运行模式

### 1. Home Screen PWA

- 使用 `vite-plugin-pwa`
- 有完整 manifest 与安装图标
- Service Worker 只在 Web / PWA 运行时注册
- 适合直接在 iPhone Safari 中使用并“添加到主屏幕”

本地开发：

```bash
cd iphone-web
bun run dev
```

构建：

```bash
cd iphone-web
bun run build
```

### 2. Capacitor iOS Shell

- 原生壳默认加载 `dist/` 里的静态资源
- 原生壳里默认不注册 PWA Service Worker，减少 Xcode 调试时的缓存干扰
- 适合在 iMac / MacBook 上直接打开 Xcode 调 UI、调交互、调 WebView 行为

如果你想接近热更新的体验，可以先开一个局域网可访问的 Vite 服务：

```bash
cd iphone-web
bun run dev:host
```

再执行：

```bash
cd iphone-web
CAP_SERVER_URL=http://192.168.x.x:5173 bun run ios:sync
```

调试结束后，去掉 `CAP_SERVER_URL` 再执行一次 `bun run ios:sync`，恢复为本地打包资源。

## CI 当前验证什么

仓库里的 `iphone-web` 工作流当前只做：

- `bun install --frozen-lockfile`
- `bun run build`

它不会做：

- `bun run ios:add`
- `bun run ios:sync`
- Xcode 编译
- iOS 模拟器或真机验证

所以现在的 CI 只证明 Web 构建链可用，不代表原生 iOS 壳已经被自动化验证。

## Windows 本地辅助脚本

仓库根目录的 `scripts/build_iphone_web.ps1` 是一个本地 Windows 辅助脚本，用来顺手执行：

- `bun install`
- `bun run build`

它不是当前 GitHub Actions 的实际执行入口。
