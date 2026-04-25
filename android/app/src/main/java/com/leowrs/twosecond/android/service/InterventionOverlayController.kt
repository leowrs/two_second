package com.leowrs.twosecond.android.service

import android.accessibilityservice.AccessibilityService
import android.graphics.Color
import android.graphics.PixelFormat
import android.os.CountDownTimer
import android.text.Editable
import android.text.TextWatcher
import android.util.Log
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.leowrs.twosecond.android.BuildConfig
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.Decision
import com.leowrs.twosecond.android.model.IntentionCategories
import com.leowrs.twosecond.android.model.SUPPORTED_SESSION_OUTCOMES
import com.leowrs.twosecond.android.model.formatDuration
import com.leowrs.twosecond.android.model.formatPrompt
import kotlin.math.max

class InterventionOverlayController(
    private val service: AccessibilityService,
    private val onDecision: (Decision, String, String) -> Unit,
) {
    private val windowManager: WindowManager =
        service.getSystemService(WindowManager::class.java)

    private var rootView: View? = null
    private var countdownTimer: CountDownTimer? = null

    val isShowing: Boolean
        get() = rootView != null

    fun show(
        rule: AppRule,
        appLabel: String,
        effectiveDelaySeconds: Int,
        triggerCountToday: Int,
    ): Boolean {
        dismissImmediate()

        val context = service
        val root = FrameLayout(context).apply {
            setBackgroundColor(Color.parseColor("#D90B1220"))
        }

        val scrollView = ScrollView(context)
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#111827"))
            setPadding(dp(24), dp(24), dp(24), dp(24))
        }
        scrollView.addView(
            card,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
            ),
        )

        val container = FrameLayout(context).apply {
            addView(
                scrollView,
                FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.WRAP_CONTENT,
                    Gravity.CENTER,
                ).apply {
                    leftMargin = dp(20)
                    rightMargin = dp(20)
                },
            )
        }
        root.addView(
            container,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
            ),
        )

        fun label(text: String, sizeSp: Float, color: String, bold: Boolean = false): TextView {
            return TextView(context).apply {
                this.text = text
                setTextColor(Color.parseColor(color))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
                if (bold) {
                    typeface = android.graphics.Typeface.DEFAULT_BOLD
                }
            }
        }

        card.addView(label("有意识地打开它", 14f, "#7DD3FC", bold = true))
        card.addView(spacer(height = 8))
        card.addView(label(rule.promptTitle, 24f, "#F9FAFB", bold = true))
        card.addView(spacer(height = 12))
        card.addView(
            label(
                formatPrompt(rule.promptBody, appLabel, rule.packageName),
                16f,
                "#D1D5DB",
            )
        )
        card.addView(spacer(height = 12))
        card.addView(label("目标应用：$appLabel · 今日第 ${max(triggerCountToday, 1)} 次", 13f, "#9CA3AF"))
        card.addView(spacer(height = 20))

        val countdownLabel = label("", 22f, "#FBBF24", bold = true)
        card.addView(countdownLabel)
        card.addView(spacer(height = 16))
        card.addView(label("这次属于哪一类？", 14f, "#E5E7EB", bold = true))
        card.addView(spacer(height = 6))
        card.addView(label("先选一个分类，再写一句更具体的目标。", 12f, "#94A3B8"))
        card.addView(spacer(height = 12))

        val categoryButtons = mutableListOf<Button>()
        var selectedCategory = ""
        var refreshUi: () -> Unit = {}
        val categoryRows = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
        }
        IntentionCategories.supported.chunked(3).forEachIndexed { rowIndex, categories ->
            val row = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
            }
            categories.forEachIndexed { index, category ->
                val button = Button(context).apply {
                    text = category.label
                    isAllCaps = false
                    setOnClickListener {
                        selectedCategory = category.wireValue
                        refreshCategoryButtons(categoryButtons, selectedCategory)
                        refreshUi()
                    }
                }
                categoryButtons += button
                row.addView(
                    button,
                    LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                        if (index < categories.lastIndex) {
                            rightMargin = dp(8)
                        }
                    },
                )
            }
            categoryRows.addView(
                row,
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                ).apply {
                    if (rowIndex > 0) {
                        topMargin = dp(8)
                    }
                },
            )
        }
        card.addView(categoryRows)
        card.addView(spacer(height = 16))

        card.addView(label("你现在打开这个应用，具体要完成什么？", 14f, "#E5E7EB", bold = true))
        card.addView(spacer(height = 6))
        card.addView(label("例如：回一条消息、查一条通知、发一个文件。", 12f, "#94A3B8"))
        card.addView(spacer(height = 12))

        val intentionInput = EditText(context).apply {
            hint = "例如：回复项目群一条消息"
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            setBackgroundColor(Color.parseColor("#0F172A"))
            setPadding(dp(16), dp(14), dp(16), dp(14))
            setSingleLine(false)
            minLines = 2
            maxLines = 4
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
        }
        card.addView(
            intentionInput,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            ),
        )
        card.addView(spacer(height = 10))

        val quickActions = listOf("回复一条消息", "看一条通知", "发一个文件", "处理一件急事")
        val chipRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
        }
        quickActions.forEach { action ->
            chipRow.addView(
                Button(context).apply {
                    text = action
                    isAllCaps = false
                    setOnClickListener {
                        intentionInput.setText(action)
                        intentionInput.setSelection(action.length)
                    }
                },
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                ).apply {
                    rightMargin = dp(8)
                },
            )
        }
        card.addView(HorizontalScrollView(context).apply { addView(chipRow) })
        card.addView(spacer(height = 10))

        val hintLabel = label("继续前先写清楚当前要做的事。", 12f, "#94A3B8")
        card.addView(hintLabel)
        card.addView(spacer(height = 20))

        val buttonRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_HORIZONTAL
        }
        val dismissButton = Button(context).apply {
            text = rule.dismissLabel
            isAllCaps = false
        }
        val continueButton = Button(context).apply {
            text = rule.continueLabel
            isAllCaps = false
            isEnabled = false
        }
        buttonRow.addView(
            dismissButton,
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                rightMargin = dp(8)
            },
        )
        buttonRow.addView(
            continueButton,
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                leftMargin = dp(8)
            },
        )
        card.addView(buttonRow)
        card.addView(spacer(height = 12))
        card.addView(
            label(
                "Android 版本在放弃时会返回桌面，不能像 Windows 版一样强制结束第三方应用。",
                12f,
                "#6B7280",
            )
        )

        var countdownComplete = effectiveDelaySeconds <= 0
        var remainingSeconds = max(effectiveDelaySeconds, 0)

        fun currentIntention(): String = intentionInput.text?.toString()?.trim().orEmpty()
        fun currentCategory(): String = selectedCategory.trim()

        refreshUi = {
            countdownLabel.text = if (remainingSeconds > 0) {
                "${remainingSeconds} 秒后可继续"
            } else {
                "现在可以继续"
            }

            val ready = countdownComplete && currentCategory().isNotBlank() && currentIntention().isNotBlank()
            continueButton.isEnabled = ready
            hintLabel.text = when {
                currentCategory().isBlank() -> "继续前先选一个分类。"
                currentIntention().isBlank() -> "继续前先写清楚当前要做的事。"
                !countdownComplete -> "再等 ${remainingSeconds} 秒，然后带着这个目标继续。"
                else -> "可以继续了。继续后会开始记录这次前台使用时长。"
            }
        }

        intentionInput.addTextChangedListener(
            object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
                override fun afterTextChanged(s: Editable?) {
                    refreshUi()
                }
            },
        )

        dismissButton.setOnClickListener {
            val intention = currentIntention()
            val category = currentCategory()
            dismissImmediate()
            onDecision(Decision.DISMISS, category, intention)
        }

        continueButton.setOnClickListener {
            val category = currentCategory()
            val intention = currentIntention()
            if (category.isBlank()) {
                hintLabel.text = "继续前需要先选一个分类。"
                return@setOnClickListener
            }
            if (intention.isBlank()) {
                hintLabel.text = "继续前需要先说明你要做什么。"
                return@setOnClickListener
            }
            dismissImmediate()
            onDecision(Decision.CONTINUE, category, intention)
        }

        val layoutParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_FULLSCREEN or
                WindowManager.LayoutParams.FLAG_DIM_BEHIND,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            dimAmount = 0.65f
            softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
            title = "two_second_android_overlay"
        }

        observeOverlayAttachment(root, "intervention")
        if (!addOverlayView(root, layoutParams, "intervention")) {
            return false
        }
        rootView = root
        debugLog("show intervention added root=${System.identityHashCode(root)} parent=${root.parent != null}")
        refreshCategoryButtons(categoryButtons, selectedCategory)
        refreshUi()

        countdownTimer = object : CountDownTimer(max(effectiveDelaySeconds, 0) * 1000L, 250L) {
            override fun onTick(millisUntilFinished: Long) {
                remainingSeconds = max(((millisUntilFinished + 999L) / 1000L).toInt(), 0)
                refreshUi()
            }

            override fun onFinish() {
                remainingSeconds = 0
                countdownComplete = true
                refreshUi()
            }
        }.also { timer ->
            if (effectiveDelaySeconds > 0) {
                timer.start()
            }
        }

        root.post {
            intentionInput.requestFocus()
            val imm = context.getSystemService(InputMethodManager::class.java)
            imm?.showSoftInput(intentionInput, InputMethodManager.SHOW_IMPLICIT)
        }
        return true
    }

    fun dismissImmediate() {
        countdownTimer?.cancel()
        countdownTimer = null
        val view = rootView ?: return
        rootView = null
        debugLog("dismiss root=${System.identityHashCode(view)} parent=${view.parent != null}")
        try {
            windowManager.removeViewImmediate(view)
        } catch (error: RuntimeException) {
            debugLog("dismiss failed ${error.javaClass.simpleName}: ${error.message.orEmpty()}")
        }
    }

    fun showSessionReview(
        appLabel: String,
        durationSeconds: Int,
        onSessionOutcome: (String) -> Unit,
    ): Boolean {
        dismissImmediate()

        val context = service
        val root = FrameLayout(context).apply {
            setBackgroundColor(Color.parseColor("#C0111827"))
        }
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#111827"))
            setPadding(dp(24), dp(24), dp(24), dp(24))
        }
        val container = FrameLayout(context).apply {
            addView(
                card,
                FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.WRAP_CONTENT,
                    Gravity.CENTER,
                ).apply {
                    leftMargin = dp(24)
                    rightMargin = dp(24)
                },
            )
        }
        root.addView(
            container,
            FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
            ),
        )

        fun label(text: String, sizeSp: Float, color: String, bold: Boolean = false): TextView {
            return TextView(context).apply {
                this.text = text
                setTextColor(Color.parseColor(color))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
                if (bold) {
                    typeface = android.graphics.Typeface.DEFAULT_BOLD
                }
            }
        }

        card.addView(label("这次使用结束了", 14f, "#7DD3FC", bold = true))
        card.addView(spacer(height = 8))
        card.addView(label("$appLabel · 已记录 ${formatDuration(durationSeconds)}", 22f, "#F9FAFB", bold = true))
        card.addView(spacer(height = 12))
        card.addView(label("顺手选一下，这次结果更接近哪一种？", 14f, "#D1D5DB"))
        card.addView(spacer(height = 16))

        SUPPORTED_SESSION_OUTCOMES.forEachIndexed { index, outcome ->
            card.addView(
                Button(context).apply {
                    text = outcome
                    isAllCaps = false
                    setOnClickListener {
                        dismissImmediate()
                        onSessionOutcome(outcome)
                    }
                },
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                ).apply {
                    if (index > 0) {
                        topMargin = dp(8)
                    }
                },
            )
        }

        val layoutParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_FULLSCREEN or
                WindowManager.LayoutParams.FLAG_DIM_BEHIND,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            dimAmount = 0.55f
            title = "two_second_android_session_review"
        }

        observeOverlayAttachment(root, "session_review")
        if (!addOverlayView(root, layoutParams, "session_review")) {
            return false
        }
        rootView = root
        debugLog("show session_review added root=${System.identityHashCode(root)} parent=${root.parent != null}")
        return true
    }

    private fun dp(value: Int): Int {
        return TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value.toFloat(),
            service.resources.displayMetrics,
        ).toInt()
    }

    private fun spacer(height: Int): View {
        return View(service).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                height,
            )
        }
    }

    private fun refreshCategoryButtons(buttons: List<Button>, selectedCategory: String) {
        buttons.forEach { button ->
            val isSelected = button.text.toString() == selectedCategory
            button.setBackgroundColor(
                Color.parseColor(
                    if (isSelected) "#2563EB" else "#1F2937",
                ),
            )
            button.setTextColor(Color.WHITE)
        }
    }

    private fun observeOverlayAttachment(root: View, label: String) {
        if (!BuildConfig.DEBUG) {
            return
        }
        root.addOnAttachStateChangeListener(
            object : View.OnAttachStateChangeListener {
                override fun onViewAttachedToWindow(view: View) {
                    debugLog("$label attached root=${System.identityHashCode(view)}")
                }

                override fun onViewDetachedFromWindow(view: View) {
                    debugLog("$label detached root=${System.identityHashCode(view)}")
                    if (rootView === view) {
                        countdownTimer?.cancel()
                        countdownTimer = null
                        rootView = null
                    }
                }
            },
        )
    }

    private fun addOverlayView(
        root: View,
        layoutParams: WindowManager.LayoutParams,
        label: String,
    ): Boolean {
        return try {
            windowManager.addView(root, layoutParams)
            true
        } catch (error: RuntimeException) {
            debugLog("show $label failed ${error.javaClass.simpleName}: ${error.message.orEmpty()}")
            false
        }
    }

    private fun debugLog(message: String) {
        if (BuildConfig.DEBUG) {
            Log.d(TAG, message)
        }
    }
}

private const val TAG = "InterventionOverlay"
