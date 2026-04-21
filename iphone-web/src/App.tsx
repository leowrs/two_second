import { Browser } from "@capacitor/browser";
import { Capacitor } from "@capacitor/core";
import type { CSSProperties, FormEvent } from "react";
import { useEffect, useMemo, useState } from "react";

type Target = {
  id: string;
  name: string;
  label: string;
  description: string;
  url: string;
  accent: string;
  waitSeconds: number;
  sessionMinutes: number;
  cooldownMinutes: number;
  cooldownUntil?: string;
};

type SessionOutcome = "dismissed" | "opened" | "completed";

type SessionLog = {
  id: string;
  targetId: string;
  targetName: string;
  intention: string;
  outcome: SessionOutcome;
  createdAt: string;
  openedAt?: string;
  endedAt?: string;
  durationSeconds?: number;
};

type ActiveSession = {
  id: string;
  targetId: string;
  targetName: string;
  url: string;
  intention: string;
  openedAt: string;
};

type TargetDraft = {
  name: string;
  url: string;
  waitSeconds: number;
  sessionMinutes: number;
  cooldownMinutes: number;
};

const TARGETS_KEY = "two_second_iphone_targets";
const LOGS_KEY = "two_second_iphone_logs";
const SESSION_KEY = "two_second_iphone_active_session";

const accentPalette = ["#f97316", "#22c55e", "#38bdf8", "#f43f5e", "#a855f7", "#facc15"];

const defaultTargets: Target[] = [
  {
    id: "instagram",
    name: "Instagram",
    label: "刷一下图",
    description: "先确认你是回复消息，还是只是想无意识划几下。",
    url: "https://www.instagram.com/",
    accent: "#f97316",
    waitSeconds: 8,
    sessionMinutes: 10,
    cooldownMinutes: 20,
  },
  {
    id: "youtube",
    name: "YouTube",
    label: "看一个视频",
    description: "把“只看一会儿”拆成具体目的，避免自动连播。",
    url: "https://m.youtube.com/",
    accent: "#ef4444",
    waitSeconds: 10,
    sessionMinutes: 15,
    cooldownMinutes: 30,
  },
  {
    id: "reddit",
    name: "Reddit",
    label: "查一个帖",
    description: "确认是解决问题，还是准备把十分钟丢进时间黑洞。",
    url: "https://www.reddit.com/",
    accent: "#fb923c",
    waitSeconds: 8,
    sessionMinutes: 10,
    cooldownMinutes: 20,
  },
  {
    id: "x",
    name: "X",
    label: "看下动态",
    description: "如果你说不清想看什么，这次大概率并不值得打开。",
    url: "https://x.com/",
    accent: "#38bdf8",
    waitSeconds: 9,
    sessionMinutes: 8,
    cooldownMinutes: 20,
  },
  {
    id: "bilibili",
    name: "Bilibili",
    label: "点开一个视频",
    description: "给这次打开一个明确任务，不要让推荐流接管注意力。",
    url: "https://m.bilibili.com/",
    accent: "#22c55e",
    waitSeconds: 10,
    sessionMinutes: 15,
    cooldownMinutes: 30,
  },
];

const emptyDraft: TargetDraft = {
  name: "",
  url: "",
  waitSeconds: 8,
  sessionMinutes: 10,
  cooldownMinutes: 20,
};

function loadJson<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") {
    return fallback;
  }
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function formatDuration(seconds: number): string {
  const totalSeconds = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(totalSeconds / 60);
  const remainingSeconds = totalSeconds % 60;
  if (minutes <= 0) {
    return `${remainingSeconds} 秒`;
  }
  return `${minutes} 分 ${remainingSeconds} 秒`;
}

function formatRelative(iso: string, nowMs: number): string {
  const diffSeconds = Math.round((nowMs - Date.parse(iso)) / 1000);
  if (diffSeconds < 60) {
    return `${Math.max(diffSeconds, 0)} 秒前`;
  }
  if (diffSeconds < 3600) {
    return `${Math.floor(diffSeconds / 60)} 分钟前`;
  }
  return `${Math.floor(diffSeconds / 3600)} 小时前`;
}

function randomId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function clampMinutes(value: number): number {
  return Math.min(180, Math.max(1, Math.round(value)));
}

export default function App() {
  const [targets, setTargets] = useState<Target[]>(() => loadJson(TARGETS_KEY, defaultTargets));
  const [logs, setLogs] = useState<SessionLog[]>(() => loadJson(LOGS_KEY, []));
  const [activeSession, setActiveSession] = useState<ActiveSession | null>(() => loadJson(SESSION_KEY, null));
  const [focusedTargetId, setFocusedTargetId] = useState<string | null>(null);
  const [countdownRemaining, setCountdownRemaining] = useState(0);
  const [intention, setIntention] = useState("");
  const [draft, setDraft] = useState<TargetDraft>(emptyDraft);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const isNativeShell = Capacitor.isNativePlatform();
  const runtimeLabel = isNativeShell ? "Capacitor iOS Shell" : "Home Screen PWA";

  const focusedTarget = focusedTargetId
    ? targets.find((target) => target.id === focusedTargetId) ?? null
    : null;

  useEffect(() => {
    window.localStorage.setItem(TARGETS_KEY, JSON.stringify(targets));
  }, [targets]);

  useEffect(() => {
    window.localStorage.setItem(LOGS_KEY, JSON.stringify(logs));
  }, [logs]);

  useEffect(() => {
    if (activeSession) {
      window.localStorage.setItem(SESSION_KEY, JSON.stringify(activeSession));
      return;
    }
    window.localStorage.removeItem(SESSION_KEY);
  }, [activeSession]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!focusedTarget) {
      return;
    }
    setCountdownRemaining(focusedTarget.waitSeconds);
  }, [focusedTargetId, focusedTarget?.waitSeconds]);

  useEffect(() => {
    if (!focusedTargetId || countdownRemaining <= 0) {
      return;
    }
    const timer = window.setInterval(() => {
      setCountdownRemaining((current) => Math.max(0, current - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [focusedTargetId, countdownRemaining]);

  const stats = useMemo(() => {
    const completed = logs.filter((entry) => entry.outcome === "completed");
    const opened = logs.filter((entry) => entry.outcome === "opened" || entry.outcome === "completed");
    const dismissed = logs.filter((entry) => entry.outcome === "dismissed");
    const totalDuration = completed.reduce((sum, entry) => sum + (entry.durationSeconds ?? 0), 0);
    return {
      opened: opened.length,
      dismissed: dismissed.length,
      completed: completed.length,
      totalDuration,
    };
  }, [logs]);

  const activeSessionSeconds = activeSession
    ? Math.max(1, Math.round((nowMs - Date.parse(activeSession.openedAt)) / 1000))
    : 0;

  function openIntervention(targetId: string) {
    setFocusedTargetId(targetId);
    setIntention("");
    setLaunchError(null);
  }

  function closeIntervention() {
    setFocusedTargetId(null);
    setCountdownRemaining(0);
    setIntention("");
    setLaunchError(null);
  }

  function addDismissedLog(target: Target) {
    const entry: SessionLog = {
      id: randomId(),
      targetId: target.id,
      targetName: target.name,
      intention: intention.trim(),
      outcome: "dismissed",
      createdAt: new Date().toISOString(),
    };
    setLogs((current) => [entry, ...current].slice(0, 60));
  }

  async function openTargetUrl(url: string): Promise<"external" | "same-tab"> {
    try {
      await Browser.open({
        url,
        ...(Capacitor.getPlatform() === "web" ? { windowName: "_blank" } : {}),
        ...(Capacitor.getPlatform() === "ios" ? { presentationStyle: "fullscreen" as const } : {}),
      });
      return "external";
    } catch (error) {
      console.error("Failed to open target with Capacitor Browser.", error);
    }

    const popup = window.open(url, "_blank", "noopener,noreferrer");
    if (popup) {
      return "external";
    }

    return "same-tab";
  }

  async function launchTarget() {
    if (!focusedTarget || countdownRemaining > 0 || !intention.trim()) {
      return;
    }

    setLaunchError(null);

    const normalizedUrl = focusedTarget.url.startsWith("http")
      ? focusedTarget.url
      : `https://${focusedTarget.url}`;

    const openMode = await openTargetUrl(normalizedUrl);
    const openedAt = new Date().toISOString();
    const sessionId = randomId();

    const session: ActiveSession = {
      id: sessionId,
      targetId: focusedTarget.id,
      targetName: focusedTarget.name,
      url: focusedTarget.url,
      intention: intention.trim(),
      openedAt,
    };

    const entry: SessionLog = {
      id: sessionId,
      targetId: focusedTarget.id,
      targetName: focusedTarget.name,
      intention: intention.trim(),
      outcome: "opened",
      createdAt: openedAt,
      openedAt,
    };

    const nextLogs = [entry, ...logs].slice(0, 60);

    window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    window.localStorage.setItem(LOGS_KEY, JSON.stringify(nextLogs));

    setActiveSession(session);
    setLogs(nextLogs);
    closeIntervention();

    if (openMode === "same-tab") {
      try {
        window.location.assign(normalizedUrl);
      } catch (error) {
        console.error("Failed to navigate to target URL.", error);
        setLaunchError("目标没有成功打开，请检查当前设备是否允许外部跳转后再试。");
      }
    }
  }

  function endSession() {
    if (!activeSession) {
      return;
    }

    const endedAt = new Date().toISOString();
    const durationSeconds = Math.max(
      1,
      Math.round((Date.parse(endedAt) - Date.parse(activeSession.openedAt)) / 1000),
    );

    setTargets((current) =>
      current.map((target) =>
        target.id === activeSession.targetId
          ? {
              ...target,
              cooldownUntil: new Date(
                Date.now() + target.cooldownMinutes * 60 * 1000,
              ).toISOString(),
            }
          : target,
      ),
    );

    setLogs((current) =>
      current.map((entry) =>
        entry.id === activeSession.id
          ? {
              ...entry,
              outcome: "completed",
              endedAt,
              durationSeconds,
            }
          : entry,
      ),
    );

    setActiveSession(null);
  }

  function addTarget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = draft.name.trim();
    const url = draft.url.trim();
    if (!name || !url) {
      return;
    }

    const target: Target = {
      id: randomId(),
      name,
      label: "自定义入口",
      description: "把分心入口变成一条有意图的决定。",
      url,
      accent: accentPalette[targets.length % accentPalette.length],
      waitSeconds: Math.min(30, Math.max(3, Math.round(draft.waitSeconds))),
      sessionMinutes: clampMinutes(draft.sessionMinutes),
      cooldownMinutes: clampMinutes(draft.cooldownMinutes),
    };

    setTargets((current) => [target, ...current]);
    setDraft(emptyDraft);
  }

  function removeTarget(targetId: string) {
    setTargets((current) => current.filter((target) => target.id !== targetId));
    if (focusedTargetId === targetId) {
      closeIntervention();
    }
  }

  return (
    <main className="app-shell">
      <div className="ambient ambient-left" />
      <div className="ambient ambient-right" />

      <section className="hero-panel">
        <div className="eyebrow">two_second iPhone</div>
        <h1>先停两秒，再决定这次打开值不值得。</h1>
        <p className="hero-copy">
          这是一个给 iPhone 用的轻量版本：先写下意图，再打开分心入口。当前版本已经支持
          作为 Xcode 可调试的 Capacitor 原生壳运行，但仍然不是系统级 App Shield。
        </p>

        <div className="metrics-strip">
          <article>
            <span>继续打开</span>
            <strong>{stats.opened}</strong>
          </article>
          <article>
            <span>成功放弃</span>
            <strong>{stats.dismissed}</strong>
          </article>
          <article>
            <span>记录停留</span>
            <strong>{formatDuration(stats.totalDuration)}</strong>
          </article>
        </div>

        {activeSession ? (
          <div className="session-banner">
            <div>
              <span className="eyebrow">当前会话</span>
              <h2>{activeSession.targetName}</h2>
              <p>{activeSession.intention}</p>
            </div>
            <div className="session-actions">
              <strong>{formatDuration(activeSessionSeconds)}</strong>
              <button type="button" onClick={endSession}>
                我回来了，结束这次会话
              </button>
            </div>
          </div>
        ) : (
          <div className="session-banner session-banner-idle">
            <div>
              <span className="eyebrow">{runtimeLabel}</span>
              <h2>{isNativeShell ? "当前运行在原生 iOS 壳里，可直接从 Xcode 调试。" : "装到主屏幕后再用，会更像真正的手机应用。"}</h2>
              <p>
                {isNativeShell
                  ? "你现在拿到的是 Web 前端加 Capacitor 容器的组合，后续可以在 iMac 上继续接入更深的 iOS 能力。"
                  : "Safari 右下角分享，添加到主屏幕。之后把它放在分心 app 附近。迁到 Mac 后也可以直接生成 iOS 原生壳。"}
              </p>
            </div>
          </div>
        )}
      </section>

      <section className="section-head">
        <div>
          <span className="eyebrow">Quick Targets</span>
          <h2>把分心入口先变成一个需要思考的按钮。</h2>
        </div>
        <p>每个入口都带独立等待时间、建议会话长度和冷却时间。</p>
      </section>

      <section className="target-grid">
        {targets.map((target) => {
          const cooldownMs = target.cooldownUntil ? Date.parse(target.cooldownUntil) - nowMs : 0;
          const cooling = cooldownMs > 0;
          return (
            <article
              key={target.id}
              className="target-card"
              style={{ "--accent": target.accent } as CSSProperties}
            >
              <div className="target-header">
                <div>
                  <span className="eyebrow">{target.label}</span>
                  <h3>{target.name}</h3>
                </div>
                <button type="button" className="ghost-button" onClick={() => removeTarget(target.id)}>
                  删除
                </button>
              </div>
              <p>{target.description}</p>
              <dl>
                <div>
                  <dt>暂停</dt>
                  <dd>{target.waitSeconds} 秒</dd>
                </div>
                <div>
                  <dt>建议会话</dt>
                  <dd>{target.sessionMinutes} 分钟</dd>
                </div>
                <div>
                  <dt>冷却</dt>
                  <dd>{target.cooldownMinutes} 分钟</dd>
                </div>
              </dl>
              {cooling ? (
                <div className="cooldown-pill">冷却中，还要等 {Math.ceil(cooldownMs / 60000)} 分钟</div>
              ) : (
                <div className="cooldown-pill cooldown-pill-ready">现在可以重新决定</div>
              )}
              <button type="button" className="primary-button" onClick={() => openIntervention(target.id)}>
                先暂停，再打开
              </button>
            </article>
          );
        })}
      </section>

      <section className="two-column">
        <article className="composer-panel">
          <span className="eyebrow">Custom Target</span>
          <h2>把你最常失控的入口加进来。</h2>
          <form className="target-form" onSubmit={addTarget}>
            <label>
              目标名称
              <input
                value={draft.name}
                onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))}
                placeholder="例如：知乎 / 小红书 / 某个论坛"
              />
            </label>
            <label>
              目标 URL
              <input
                value={draft.url}
                onChange={(event) => setDraft((current) => ({ ...current, url: event.target.value }))}
                placeholder="https://..."
              />
            </label>
            <div className="inline-fields">
              <label>
                等待秒数
                <input
                  type="number"
                  min={3}
                  max={30}
                  value={draft.waitSeconds}
                  onChange={(event) =>
                    setDraft((current) => ({
                      ...current,
                      waitSeconds: Number(event.target.value) || 8,
                    }))
                  }
                />
              </label>
              <label>
                建议会话
                <input
                  type="number"
                  min={1}
                  max={180}
                  value={draft.sessionMinutes}
                  onChange={(event) =>
                    setDraft((current) => ({
                      ...current,
                      sessionMinutes: Number(event.target.value) || 10,
                    }))
                  }
                />
              </label>
              <label>
                冷却时间
                <input
                  type="number"
                  min={1}
                  max={180}
                  value={draft.cooldownMinutes}
                  onChange={(event) =>
                    setDraft((current) => ({
                      ...current,
                      cooldownMinutes: Number(event.target.value) || 20,
                    }))
                  }
                />
              </label>
            </div>
            <button type="submit" className="primary-button">
              添加一个新的分心入口
            </button>
          </form>
        </article>

        <article className="timeline-panel">
          <span className="eyebrow">Activity Log</span>
          <h2>你最近是主动打开，还是已经开始会放弃了？</h2>
          <div className="timeline-list">
            {logs.length === 0 ? (
              <p className="empty-state">还没有日志。先从一个最常失控的入口开始。</p>
            ) : (
              logs.map((entry) => (
                <article key={entry.id} className="timeline-entry">
                  <div className="timeline-topline">
                    <strong>{entry.targetName}</strong>
                    <span>{formatRelative(entry.createdAt, nowMs)}</span>
                  </div>
                  <p>{entry.intention || "这次没有填写意图。"}</p>
                  <div className="timeline-meta">
                    <span>结果：{entry.outcome === "dismissed" ? "放弃打开" : entry.outcome === "completed" ? "已结束会话" : "已打开目标"}</span>
                    {entry.durationSeconds ? <span>停留：{formatDuration(entry.durationSeconds)}</span> : null}
                  </div>
                </article>
              ))
            )}
          </div>
        </article>
      </section>

      <section className="install-panel">
        <div>
          <span className="eyebrow">Roadmap</span>
          <h2>下一步做什么已经写进仓库文档。</h2>
          <p>
            当前版本先把 one sec 的核心体验搬到 iPhone 可用范围内。更深的 iOS 原生拦截会在
            `docs/iphone-version-plan.md` 里继续推进。
          </p>
        </div>
        <div className="roadmap-chip">仓库文档：docs/iphone-version-plan.md</div>
      </section>

      {focusedTarget ? (
        <div className="overlay">
          <section className="intervention-sheet">
            <span className="eyebrow">Pause Layer</span>
            <h2>这次为什么要打开 {focusedTarget.name}？</h2>
            <p>{focusedTarget.description}</p>

            <div className="breathing-orb" style={{ "--accent": focusedTarget.accent } as CSSProperties}>
              <div className="orb-core">
                <strong>{countdownRemaining === 0 ? "继续前再想一遍" : `${countdownRemaining}s`}</strong>
                <span>{countdownRemaining === 0 ? "现在可以决定" : "缓一口气，别立刻点开"}</span>
              </div>
            </div>

            <label className="intention-field">
              当前意图
              <textarea
                value={intention}
                onChange={(event) => setIntention(event.target.value)}
                placeholder="例如：回复导师消息 / 查一个教程 / 找一个链接"
              />
            </label>

            {launchError ? <p className="launch-error">{launchError}</p> : null}

            <div className="sheet-meta">
              <span>建议会话：{focusedTarget.sessionMinutes} 分钟</span>
              <span>结束后冷却：{focusedTarget.cooldownMinutes} 分钟</span>
            </div>

            <div className="sheet-actions">
              <button
                type="button"
                className="ghost-button"
                onClick={() => {
                  addDismissedLog(focusedTarget);
                  closeIntervention();
                }}
              >
                不打开了
              </button>
              <button
                type="button"
                className="primary-button"
                disabled={countdownRemaining > 0 || !intention.trim()}
                onClick={launchTarget}
              >
                打开 {focusedTarget.name}
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </main>
  );
}
