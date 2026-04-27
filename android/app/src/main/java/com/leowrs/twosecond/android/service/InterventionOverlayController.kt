package com.leowrs.twosecond.android.service

import android.accessibilityservice.AccessibilityService
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.CountDownTimer
import android.text.Editable
import android.text.TextWatcher
import android.util.Log
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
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
            setBackgroundColor(color("#DDF3EFE7"))
        }

        val scrollView = ScrollView(context).apply {
            clipToPadding = false
            overScrollMode = View.OVER_SCROLL_IF_CONTENT_SCROLLS
            setPadding(0, dp(24), 0, dp(24))
        }
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded("#FFFCF7", 8, "#E0DDD3")
            elevation = dp(10).toFloat()
            setPadding(dp(20), dp(20), dp(20), dp(18))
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
                    leftMargin = dp(18)
                    rightMargin = dp(18)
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

        fun label(text: String, sizeSp: Float, colorValue: String, bold: Boolean = false): TextView {
            return TextView(context).apply {
                this.text = text
                includeFontPadding = true
                setLineSpacing(dp(2).toFloat(), 1f)
                setTextColor(color(colorValue))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
                if (bold) {
                    typeface = Typeface.DEFAULT_BOLD
                }
            }
        }

        card.addView(label("two_second", 12f, "#8B7D66", bold = true))
        card.addView(spacer(height = 8))
        card.addView(label(rule.promptTitle, 23f, "#1F2933", bold = true))
        card.addView(spacer(height = 10))
        card.addView(
            label(
                formatPrompt(rule.promptBody, appLabel, rule.packageName),
                16f,
                "#4D5562",
            )
        )
        card.addView(spacer(height = 10))
        card.addView(label("$appLabel · 今日第 ${max(triggerCountToday, 1)} 次", 13f, "#7B725F"))
        card.addView(spacer(height = 16))

        val countdownLabel = label("", 20f, "#8B5E10", bold = true)
        card.addView(countdownLabel)
        card.addView(spacer(height = 14))
        card.addView(label("这次的目的", 14f, "#27313F", bold = true))
        card.addView(spacer(height = 8))

        val categoryButtons = mutableListOf<TextView>()
        var selectedCategory = ""
        var refreshUi: () -> Unit = {}
        val categoryRows = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
        }
        IntentionCategories.supported.chunked(2).forEachIndexed { rowIndex, categories ->
            val row = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
            }
            categories.forEachIndexed { index, category ->
                val button = TextView(context).apply {
                    text = category.label
                    tag = category.wireValue
                    gravity = Gravity.CENTER
                    includeFontPadding = false
                    minHeight = dp(42)
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
                    typeface = Typeface.DEFAULT_BOLD
                    isClickable = true
                    isFocusable = true
                    setPadding(dp(10), 0, dp(10), 0)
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
                            rightMargin = dp(10)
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
                        topMargin = dp(10)
                    }
                },
            )
        }
        card.addView(categoryRows)
        card.addView(spacer(height = 14))

        card.addView(label("具体要完成什么？", 14f, "#27313F", bold = true))
        card.addView(spacer(height = 8))

        val intentionInput = EditText(context).apply {
            hint = "例如：回复项目群一条消息"
            setTextColor(color("#1F2933"))
            setHintTextColor(color("#9A9387"))
            background = rounded("#FFFFFF", 8, "#D8D2C5")
            setPadding(dp(14), dp(12), dp(14), dp(12))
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

        val quickActions = listOf("回一条消息", "查一条通知", "发一个文件", "处理急事")
        val chipRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
        }
        quickActions.forEach { action ->
            chipRow.addView(
                TextView(context).apply {
                    text = action
                    gravity = Gravity.CENTER
                    includeFontPadding = false
                    minHeight = dp(38)
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                    setTextColor(color("#4D5562"))
                    background = rounded("#F3EFE6", 8, "#DED8CB")
                    setPadding(dp(13), 0, dp(13), 0)
                    isClickable = true
                    isFocusable = true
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
        card.addView(
            HorizontalScrollView(context).apply {
                isHorizontalScrollBarEnabled = false
                overScrollMode = View.OVER_SCROLL_IF_CONTENT_SCROLLS
                addView(chipRow)
            },
        )
        card.addView(spacer(height = 10))

        val hintLabel = label("继续前先选一个目的，再写一句要做的事。", 12f, "#7B725F")
        card.addView(hintLabel)
        card.addView(spacer(height = 16))

        val buttonRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_HORIZONTAL
        }
        val dismissButton = TextView(context).apply {
            text = rule.dismissLabel
            gravity = Gravity.CENTER
            includeFontPadding = false
            typeface = Typeface.DEFAULT_BOLD
            minHeight = dp(48)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
            isClickable = true
            isFocusable = true
            background = rounded("#FFFFFF", 8, "#D6D0C2")
            setTextColor(color("#27313F"))
        }
        val continueButton = TextView(context).apply {
            text = rule.continueLabel
            gravity = Gravity.CENTER
            includeFontPadding = false
            typeface = Typeface.DEFAULT_BOLD
            minHeight = dp(48)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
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
        card.addView(spacer(height = 10))
        card.addView(
            label(
                "放弃会返回桌面；继续后开始记录这次前台使用。",
                12f,
                "#8F887C",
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
                "可以继续了"
            }

            val ready = countdownComplete && currentCategory().isNotBlank() && currentIntention().isNotBlank()
            continueButton.isEnabled = ready
            styleContinueButton(continueButton, ready)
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
            setBackgroundColor(color("#DDF3EFE7"))
        }
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded("#FFFCF7", 8, "#E0DDD3")
            elevation = dp(10).toFloat()
            setPadding(dp(20), dp(20), dp(20), dp(18))
        }
        val container = FrameLayout(context).apply {
            addView(
                card,
                FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.WRAP_CONTENT,
                    Gravity.CENTER,
                ).apply {
                    leftMargin = dp(18)
                    rightMargin = dp(18)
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

        fun label(text: String, sizeSp: Float, colorValue: String, bold: Boolean = false): TextView {
            return TextView(context).apply {
                this.text = text
                includeFontPadding = true
                setLineSpacing(dp(2).toFloat(), 1f)
                setTextColor(color(colorValue))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
                if (bold) {
                    typeface = Typeface.DEFAULT_BOLD
                }
            }
        }

        card.addView(label("two_second", 12f, "#8B7D66", bold = true))
        card.addView(spacer(height = 8))
        card.addView(label("这次使用结束了", 22f, "#1F2933", bold = true))
        card.addView(spacer(height = 12))
        card.addView(label("$appLabel · 已记录 ${formatDuration(durationSeconds)}", 15f, "#4D5562"))
        card.addView(spacer(height = 14))
        card.addView(label("这次结果更接近哪一种？", 14f, "#27313F", bold = true))
        card.addView(spacer(height = 16))

        SUPPORTED_SESSION_OUTCOMES.forEachIndexed { index, outcome ->
            card.addView(
                TextView(context).apply {
                    text = outcome
                    gravity = Gravity.CENTER
                    includeFontPadding = false
                    typeface = Typeface.DEFAULT_BOLD
                    minHeight = dp(46)
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
                    setTextColor(color("#27313F"))
                    background = rounded("#FFFFFF", 8, "#D6D0C2")
                    isClickable = true
                    isFocusable = true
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

    private fun color(value: String): Int = Color.parseColor(value)

    private fun rounded(
        fillColor: String,
        radiusDp: Int,
        strokeColor: String? = null,
        strokeWidthDp: Int = 1,
    ): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
            setColor(color(fillColor))
            if (strokeColor != null) {
                setStroke(dp(strokeWidthDp), color(strokeColor))
            }
        }
    }

    private fun refreshCategoryButtons(buttons: List<TextView>, selectedCategory: String) {
        buttons.forEach { button ->
            val isSelected = button.tag?.toString() == selectedCategory
            button.background = if (isSelected) {
                rounded("#1F2933", 8, "#1F2933")
            } else {
                rounded("#F7F2EA", 8, "#DED8CB")
            }
            button.setTextColor(color(if (isSelected) "#FFFFFF" else "#4D5562"))
        }
    }

    private fun styleContinueButton(button: TextView, isReady: Boolean) {
        button.background = if (isReady) {
            rounded("#1F2933", 8, "#1F2933")
        } else {
            rounded("#E7E1D6", 8, "#E7E1D6")
        }
        button.setTextColor(color(if (isReady) "#FFFFFF" else "#9A9387"))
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
