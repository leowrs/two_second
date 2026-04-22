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
  intentionCategory: string;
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
  intentionCategory: string;
  openedAt: string;
};

type TargetDraft = {
  name: string;
  url: string;
  waitSeconds: number;
  sessionMinutes: number;
  cooldownMinutes: number;
};

type CountStat = {
  label: string;
  count: number;
};

const TARGETS_KEY = "two_second_iphone_targets";
const LOGS_KEY = "two_second_iphone_logs";
const SESSION_KEY = "two_second_iphone_active_session";
const UNCATEGORIZED_LABEL = "未分类";
const IMPULSE_CATEGORIES = new Set(["随便看看", "无聊/拖延"]);
const INTENTION_CATEGORIES = [
  "回复消息",
  "处理工作",
  "查资料",
  "看通知",
  "随便看看",
  "无聊/拖延",
] as const;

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

const analyticsGridStyle: CSSProperties = {
  display: "grid",
  gap: "1rem",
  gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
  marginBottom: "1rem",
};

const analyticsCardStyle: CSSProperties = {
  padding: "1rem",
  borderRadius: "18px",
  background: "rgba(15, 23, 42, 0.35)",
  border: "1px solid rgba(148, 163, 184, 0.18)",
  display: "grid",
  gap: "0.75rem",
};

const analyticsListStyle: CSSProperties = {
  display: "grid",
  gap: "0.55rem",
  margin: 0,
};

const categoryPickerStyle: CSSProperties = {
  display: "grid",
  gap: "0.6rem",
};

const categoryOptionsStyle: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  gap: "0.6rem",
};

const categoryChipStyle = (selected: boolean): CSSProperties => ({
  borderRadius: "999px",
  border: `1px solid ${selected ? "rgba(248, 250, 252, 0.7)" : "rgba(148, 163, 184, 0.24)"}`,
  background: selected ? "rgba(248, 250, 252, 0.16)" : "rgba(15, 23, 42, 0.24)",
  color: "inherit",
  padding: "0.55rem 0.9rem",
  fontSize: "0.95rem",
  lineHeight: 1.2,
});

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

function normalizeString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function normalizeOutcome(value: unknown): SessionOutcome {
  return value === "dismissed" || value === "opened" || value === "completed" ? value : "dismissed";
}

function normalizeSessionLog(value: unknown): SessionLog | null {
  if (!value || typeof value !== "object") {
    return null;
  }

  const candidate = value as Partial<SessionLog>;
  const id = normalizeString(candidate.id);
  const targetId = normalizeString(candidate.targetId);
  const targetName = normalizeString(candidate.targetName);
  const createdAt = normalizeString(candidate.createdAt);

  if (!id || !targetId || !targetName || !createdAt) {
    return null;
  }

  return {
    id,
    targetId,
    targetName,
    intention: normalizeString(candidate.intention),
    intentionCategory: normalizeString(candidate.intentionCategory),
    outcome: normalizeOutcome(candidate.outcome),
    createdAt,
    openedAt: normalizeString(candidate.openedAt) || undefined,
    endedAt: normalizeString(candidate.endedAt) || undefined,
    durationSeconds:
      typeof candidate.durationSeconds === "number" && Number.isFinite(candidate.durationSeconds)
        ? candidate.durationSeconds
        : undefined,
  };
}

function loadLogs(): SessionLog[] {
  const stored = loadJson<unknown>(LOGS_KEY, []);
  if (!Array.isArray(stored)) {
    return [];
  }
  return stored.map(normalizeSessionLog).filter((entry): entry is SessionLog => Boolean(entry));
}

function normalizeActiveSession(value: unknown): ActiveSession | null {
  if (!value || typeof value !== "object") {
    return null;
  }

  const candidate = value as Partial<ActiveSession>;
  const id = normalizeString(candidate.id);
  const targetId = normalizeString(candidate.targetId);
  const targetName = normalizeString(candidate.targetName);
  const url = normalizeString(candidate.url);
  const openedAt = normalizeString(candidate.openedAt);

  if (!id || !targetId || !targetName || !url || !openedAt) {
    return null;
  }

  return {
    id,
    targetId,
    targetName,
    url,
    intention: normalizeString(candidate.intention),
    intentionCategory: normalizeString(candidate.intentionCategory),
    openedAt,
  };
}

function loadActiveSession(): ActiveSession | null {
  return normalizeActiveSession(loadJson<unknown>(SESSION_KEY, null));
}

function buildTopCounts(items: string[], limit = 3, fallbackLabel?: string): CountStat[] {
  const counts = new Map<string, number>();
  items.forEach((item) => {
    const normalized = item.trim() || fallbackLabel;
    if (!normalized) {
      return;
    }
    counts.set(normalized, (counts.get(normalized) ?? 0) + 1);
  });

  return [...counts.entries()]
    .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0], "zh-Hans-CN"))
    .slice(0, limit)
    .map(([label, count]) => ({ label, count }));
}

function getCategoryLabel(category: string): string {
  return category.trim() || UNCATEGORIZED_LABEL;
}

export default function App() {
  const [targets, setTargets] = useState<Target[]>(() => loadJson(TARGETS_KEY, defaultTargets));
  const [logs, setLogs] = useState<SessionLog[]>(() => loadLogs());
  const [activeSession, setActiveSession] = useState<ActiveSession | null>(() => loadActiveSession());
  const [focusedTargetId, setFocusedTargetId] = useState<string | null>(null);
  const [countdownRemaining, setCountdownRemaining] = useState(0);
  const [intention, setIntention] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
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
    const impulseOpens = opened.filter((entry) => IMPULSE_CATEGORIES.has(entry.intentionCategory)).length;

    return {
      opened: opened.length,
      dismissed: dismissed.length,
      completed: completed.length,
      totalDuration,
      impulseOpens,
      topCategories: buildTopCounts(logs.map((entry) => entry.intentionCategory), 3, UNCATEGORIZED_LABEL),
      topTargets: buildTopCounts(logs.map((entry) => entry.targetName), 3),
    };
  }, [logs]);

  const activeSessionSeconds = activeSession
    ? Math.max(1, Math.round((nowMs - Date.parse(activeSession.openedAt)) / 1000))
    : 0;

  function openIntervention(targetId: string) {
    setFocusedTargetId(targetId);
    setIntention("");
    setSelectedCategory("");
    setLaunchError(null);
  }

  function closeIntervention() {
    setFocusedTargetId(null);
    setCountdownRemaining(0);
    setIntention("");
    setSelectedCategory("");
    setLaunchError(null);
  }

  function addDismissedLog(target: Target) {
    const entry: SessionLog = {
      id: randomId(),
      targetId: target.id,
      targetName: target.name,
      intention: intention.trim(),
      intentionCategory: selectedCategory,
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
    if (!focusedTarget || countdownRemaining > 0 || !intention.trim() || !selectedCategory) {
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
      intentionCategory: selectedCategory,
      openedAt,
    };

    const entry: SessionLog = {
      id: sessionId,
      targetId: focusedTarget.id,
      targetName: focusedTarget.name,
      intention: intention.trim(),
      intentionCategory: selectedCategory,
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
              intentionCategory: entry.intentionCategory || activeSession.intentionCategory,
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
            <span>冲动打开</span>
            <strong>{stats.impulseOpens}</strong>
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
              <p>
                {getCategoryLabel(activeSession.intentionCategory)}
                {activeSession.intention ? ` · ${activeSession.intention}` : ""}
              </p>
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

          <div style={analyticsGridStyle}>
            <section style={analyticsCardStyle}>
              <strong>高频类别</strong>
              {stats.topCategories.length > 0 ? (
                <div style={analyticsListStyle}>
                  {stats.topCategories.map((item) => (
                    <div key={item.label} className="timeline-meta">
                      <span>{item.label}</span>
                      <span>{item.count} 次</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="empty-state">还没有足够日志来统计类别。</p>
              )}
            </section>

            <section style={analyticsCardStyle}>
              <strong>高频目标站点</strong>
              {stats.topTargets.length > 0 ? (
                <div style={analyticsListStyle}>
                  {stats.topTargets.map((item) => (
                    <div key={item.label} className="timeline-meta">
                      <span>{item.label}</span>
                      <span>{item.count} 次</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="empty-state">还没有足够日志来统计目标站点。</p>
              )}
            </section>
          </div>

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
                    <span>类别：{getCategoryLabel(entry.intentionCategory)}</span>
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

            <div style={categoryPickerStyle}>
              <strong>先选这次的目的类别</strong>
              <div style={categoryOptionsStyle}>
                {INTENTION_CATEGORIES.map((category) => {
                  const selected = selectedCategory === category;
                  return (
                    <button
                      key={category}
                      type="button"
                      style={categoryChipStyle(selected)}
                      onClick={() => setSelectedCategory(category)}
                    >
                      {category}
                    </button>
                  );
                })}
              </div>
              <span className="eyebrow">必须先选类别，倒计时结束后才能继续打开。</span>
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
              <span>类别：{getCategoryLabel(selectedCategory)}</span>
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
                disabled={countdownRemaining > 0 || !intention.trim() || !selectedCategory}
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
