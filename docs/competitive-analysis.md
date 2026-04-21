# one sec-style competitor analysis

Generated on 2026-04-21.

## Snapshot

The market splits into two different product philosophies:

1. Friction-first products that interrupt impulsive opens and try to reshape habits.
2. Lock-first products that block apps or websites as strictly as possible.

If `two_second` is meant to feel like one sec on Windows, the useful lane is not "be the harshest blocker". The useful lane is "make Windows app launches intentional with very low setup cost".

## Competitor matrix

| Product | Core mechanic | Platforms | Pricing signal | Strength | Weakness for our target |
| --- | --- | --- | --- | --- | --- |
| [one sec](https://one-sec.app/) | Friction before app or website open, with breathing, prompts, re-interventions, scheduling, and optional blocking | iOS, Android, browser, partial desktop coverage | Free for one target app, then subscription/lifetime [FAQ](https://one-sec.app/faq/) | Strongest research-backed habit-change story [Research](https://one-sec.app/research/) | Windows desktop app triggering remains weaker than mobile-first experience |
| [Jomo](https://jomo.so/) | Sessions, limits, breaks, strict mode, journaling, intentional unlock flows | iPhone, iPad, Mac, Windows waitlist [Features](https://jomo.so/features) | Free tier, annual and lifetime [Pricing](https://jomo.so/pricing) | Rich rule system and "breaks" that resemble one sec-style friction | Windows is still not shipped, so the desktop gap is open |
| [Opal](https://www.opal.so/) | Focus blocks, app limits, lock difficulty, "mindful open" flows | iPhone, Mac, Android [Site](https://www.opal.so/) | Premium subscription is expensive relative to peers [Pricing](https://www.opal.so/pricing) | Polished brand, strong reports and scheduling | Product leans toward premium focus OS, not simple Windows launch friction |
| [Freedom](https://freedom.to/) | Cross-device blocking sessions, scheduled blocks, website and app blocking | Mac, Windows, iOS, Android, Chromebook [Pricing](https://freedom.to/pricing) | Freemium plus subscription/lifetime | Strong cross-device sync and scheduling | Mental model is blocking and sync, not micro-intervention at open time |
| [Cold Turkey](https://getcoldturkey.com/pricing/) | Very hard-to-bypass desktop website and app blocks | Windows, macOS [Pricing](https://getcoldturkey.com/pricing/) | One-time purchase | Excellent Windows credibility and strictness | Deliberately harsh; weak fit if we want a gentler habit loop |
| [ScreenZen](https://screenzen.co/) | Delay before open, escalating waits, prompts, limits, streaks | Mobile-first, broader platform messaging on site | Donation-supported/free [Site](https://screenzen.co/) | Closest low-cost friction philosophy outside one sec | Windows desktop execution is less clearly established than its mobile offer |

## What one sec is actually winning on

### 1. Product story

one sec does not sell "discipline". It sells a tiny pause at the exact moment of impulse. The messaging is consistent across its homepage, FAQ, and research pages: delay the app open, make the user decide again, and let habit change happen from repetition rather than brute force. [Homepage](https://one-sec.app/), [FAQ](https://one-sec.app/faq/)

### 2. Research credibility

The strongest differentiator is not the breathing animation. It is the research-backed claim that the intervention reduces target-app openings by 57 percent over six weeks, with the "option to dismiss the open attempt" doing the most work. [Research](https://one-sec.app/research/), [PNAS abstract mirror](https://synosys.github.io/publication/phillipp-2023-smartphone/)

### 3. Pricing shape

The free tier is intentionally narrow: prove it works on one app, then upgrade for multiple apps and advanced controls. That is a strong onboarding pattern because the user experiences the core value before paying. [FAQ](https://one-sec.app/faq/), [Pro details](https://tutorials.one-sec.app/whats-included-in-one-sec-pro)

## Windows opportunity

The clean opportunity is:

- Own the "app just opened on Windows" trigger.
- Keep setup radically simpler than Cold Turkey or FocusMe.
- Stay gentler than strict blockers, but stricter than browser-only nudges.
- Start with per-executable launch friction, then add optional hardening later.

This is attractive because:

- Jomo still lists Windows as "coming soon". [Features](https://jomo.so/features)
- one sec itself does not present Windows desktop as its strongest native surface. [FAQ](https://one-sec.app/faq/)
- Cold Turkey and Freedom prove that Windows users will install local agents, but those products optimize for blocks, not behaviorally informed pauses. [Cold Turkey pricing](https://getcoldturkey.com/pricing/), [Freedom pricing](https://freedom.to/pricing)

## Product implications for `two_second`

### We should copy

- Trigger on launch, not only on timers.
- Force a clear second decision: continue or back off.
- Support per-app countdown, cooldown, and prompt text.
- Log interventions so the user can see patterns.

### We should not copy first

- Full multi-platform sync
- Browser extension complexity
- Team billing
- Large content or coaching systems
- Extreme anti-bypass hardening

## Recommended MVP position

`two_second` should position itself as:

> A Windows-native launch friction app that makes distracting desktop apps intentional before they steal attention.

That gives a narrow and defensible first release:

- better Windows trigger coverage than mobile-first habit apps
- faster setup than strict blocker suites
- closer to one sec's behavior-change model than Freedom or Cold Turkey
