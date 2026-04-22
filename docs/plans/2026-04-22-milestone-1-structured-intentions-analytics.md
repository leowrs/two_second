# Structured Intentions + Feedback Analytics Implementation Plan

> For Hermes: use subagent-driven-development / Codex to execute this plan task-by-task. Do not skip tests, docs, or git commits.

Goal: Upgrade two_second from plain free-text intent logging into a more analyzable behavior-feedback product by adding structured intention categories and richer analytics across the existing Windows desktop MVP, Android MVP, and iPhone Web/PWA.

Architecture: Keep the existing per-platform product shape intact. Extend each platform’s local data model to capture an optional intention category alongside the free-text intention, then compute richer summary/analytics views from stored logs. Do not introduce sync, networking, or new storage backends. Preserve backward compatibility with existing persisted logs/config where possible.

Tech stack: Python 3.13/Tkinter desktop app, Kotlin/Jetpack Compose Android app, React/TypeScript + Capacitor iPhone Web shell.

Non-goals:
- No re-intervention in this milestone.
- No new background services, no anti-bypass work, no cross-device sync.
- No breaking migration that discards old logs.

Definition of done:
- Users can choose a structured intention category and still provide optional free text.
- Logs persist the category on all implemented surfaces.
- Each supported surface exposes richer analytics than the current total/continue/dismiss/tracked-seconds summary.
- Tests are updated/added for all touched stacks.
- README + platform docs are updated to describe the new capability and current limitations.
- Work is committed to git with clear commits.

---

## Shared product spec

Structured intention categories for this milestone:
- 回复消息
- 处理工作
- 查资料
- 看通知
- 随便看看
- 无聊/拖延

Rules:
- Keep free-text intention input; do not replace it.
- Category selection should be optional only if needed for backward compatibility in old logs, but new interventions should require a category before continuing when the current UI already requires an intention.
- Existing old log entries without a category must still load and render sensibly as “未分类” or equivalent.
- Analytics must be derived locally from stored logs only.

Analytics required for this milestone:
- Existing totals (total / continue / dismiss / tracked time).
- Top intention categories by count.
- Top target apps/sites by count.
- “随便看看” + “无聊/拖延” combined impulse-open count.

---

## Task 1: Add shared desktop data-model support for intention categories

Objective: Extend the Windows Python model and log store to persist an intention category without breaking old data.

Files:
- Modify: `src/two_second/models.py`
- Modify: `src/two_second/activity_log.py`
- Modify: `tests/test_engine.py`
- Modify: `tests/test_localization.py`
- Create if needed: `tests/test_activity_log.py`

Requirements:
- Add a constant list/tuple of supported categories in Chinese.
- Extend `InterventionResponse`, `ActiveUsageSession`, and `LogEntry` with `intention_category`.
- Default missing category to empty string in persisted objects and to a user-facing fallback only at render time.
- Extend `ActivityLogStore.summarize()` to return:
  - `top_categories` (top 3 is enough)
  - `top_targets` (top 3 rule/app names is enough)
  - `impulse_opens` count based on category in {随便看看, 无聊/拖延}
- Preserve compatibility when reading old JSONL rows without the new field.

Testing:
- Add/adjust tests covering serialization/deserialization with and without category.
- Add tests for new summary fields and impulse-open counting.

Commit:
- `git commit -m "feat(windows): add structured intention categories to models and logs"`

## Task 2: Add structured intention UX and analytics to the Windows desktop app

Objective: Let Windows users choose a category during interception and see richer analytics in the desktop UI.

Files:
- Modify: `src/two_second/ui.py`
- Modify: `README.md`
- Modify: `docs/windows-mvp-plan.md`
- Modify: `scripts/run_smoke_test.py` if assertions need updates

Requirements:
- In the intervention overlay, add a simple category picker above or near the text intention field.
- Continue button should remain disabled until both countdown completes and a category is selected; preserve current text intention behavior, but allow free-text to remain optional if that simplifies UX. If free-text stays required too, keep validation clear.
- Persist both category and text in dismiss/continue logs.
- Upgrade the activity tab summary area so users can see:
  - existing totals
  - impulse-open count
  - top categories
  - top target apps
- Keep the UI compact; a label block above the log table is fine.
- Update smoke-test automation if needed so it can auto-fill/select a category.

Testing:
- Update tests for overlay response handling and log persistence.
- Run desktop/unit/smoke validation as documented.

Commit:
- `git commit -m "feat(windows): add structured intention picker and analytics"`

## Task 3: Add Android data-model support for intention categories

Objective: Extend Android local models/store to persist structured categories and compute richer summaries.

Files:
- Modify: `android/app/src/main/java/com/leowrs/twosecond/android/model/Models.kt`
- Modify: `android/app/src/main/java/com/leowrs/twosecond/android/data/TwoSecondStore.kt`
- Modify: `android/app/src/test/java/com/leowrs/twosecond/android/model/ModelsTest.kt`
- Create/modify tests if needed under `android/app/src/test/java/com/leowrs/twosecond/android/data/`

Requirements:
- Add a shared supported-category list/enum-like structure suitable for Compose usage.
- Extend `UsageLogEntry` and `ActiveUsageSession` with `intentionCategory`.
- Extend `AppSummary`/summary helpers with top categories, top targets, and impulse-open count.
- Preserve compatibility with old JSON rows missing category.

Testing:
- Add unit coverage for parsing old/new log JSON.
- Add summary tests for top categories/targets and impulse-open count.

Commit:
- `git commit -m "feat(android): add structured intention categories to models and store"`

## Task 4: Add Android category picker + richer analytics UI

Objective: Make the Android interception flow and management UI expose the new capability.

Files:
- Modify: `android/app/src/main/java/com/leowrs/twosecond/android/service/InterventionOverlayController.kt`
- Modify: `android/app/src/main/java/com/leowrs/twosecond/android/service/FocusGuardAccessibilityService.kt`
- Modify: `android/app/src/main/java/com/leowrs/twosecond/android/ui/MainScreen.kt`
- Modify: `android/README.md`

Requirements:
- Add category selection to the overlay flow before continue.
- Ensure dismiss/continue logs store both category and free text.
- Upgrade the summary UI to display richer analytics, at minimum:
  - impulse-open count
  - top categories
  - top target apps
- Keep the current MVP UI style and Chinese copy.

Testing:
- Update/add unit tests around service logging if practical.
- Run Android unit tests and build a debug APK successfully.

Commit:
- `git commit -m "feat(android): add structured intention picker and analytics"`

## Task 5: Add iPhone Web/PWA structured intentions and analytics

Objective: Upgrade the React/TypeScript implementation to capture categories and show richer feedback.

Files:
- Modify: `iphone-web/src/App.tsx`
- Modify: `iphone-web/README.md`
- Modify: `docs/iphone-version-plan.md`
- Modify/create tests if test infra exists; if not, add lightweight unit tests only if low-friction and consistent with the repo

Requirements:
- Add category options to the pause overlay.
- Require category selection before opening the target.
- Persist category into localStorage-backed logs and active-session lifecycle where relevant.
- Add richer analytics UI near the existing metrics/timeline, including:
  - impulse-open count
  - top categories
  - top target sites
- Keep backward compatibility with old stored logs.
- Do not add heavy new dependencies unless necessary.

Testing:
- At minimum run `bun run build` successfully.
- If there is an existing test runner, run it; otherwise avoid inventing a large new test framework in this milestone.

Commit:
- `git commit -m "feat(iphone): add structured intention picker and analytics"`

## Task 6: Final documentation pass and verification

Objective: Ensure the repo documents the milestone fully and all relevant tests/builds pass.

Files:
- Modify: `README.md`
- Modify: `docs/competitive-analysis.md` only if product-positioning wording needs update
- Modify: any platform docs touched by previous tasks

Required verification commands:
- Windows/Python:
  - `PYTHONPATH=src python -m pytest tests -q`
  - if dependency missing, install the project in editable mode first using the repo’s documented path, then rerun
- Android:
  - `cd android && ./gradlew testDebugUnitTest assembleDebug`
- iPhone Web:
  - `cd iphone-web && bun install --frozen-lockfile && bun run build`

Required final checks:
- `git diff --stat`
- `git status --short`
- ensure docs mention structured intentions + analytics on all supported surfaces

Final commit:
- Either keep the per-task commits above or squash only if necessary.
- End with a clean working tree except for any pre-existing unrelated modification that was not part of this work.

Final handoff note expected from implementer:
- concise summary of changed files
- exact test/build commands run and their outcomes
- whether any unrelated pre-existing dirty file remains (currently `android/gradlew.bat` appears modified before work begins and must be treated carefully)
