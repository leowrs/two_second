package com.leowrs.twosecond.android.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

private val LightScheme = lightColorScheme(
    primary = Color(0xFF6760A8),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFE8E5FA),
    onPrimaryContainer = Color(0xFF242047),
    secondary = Color(0xFF47685F),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFDCEBE6),
    onSecondaryContainer = Color(0xFF10201C),
    tertiary = Color(0xFF8B6D2D),
    onTertiary = Color.White,
    background = Color(0xFFF7F6F2),
    onBackground = Color(0xFF171719),
    surface = Color(0xFFFFFEFA),
    onSurface = Color(0xFF171719),
    surfaceVariant = Color(0xFFEFEDF5),
    onSurfaceVariant = Color(0xFF62606B),
    outline = Color(0xFFC9C6D2),
    outlineVariant = Color(0xFFDEDCE6),
    error = Color(0xFFB94D44),
    onError = Color.White,
)

private val DarkScheme = darkColorScheme(
    primary = Color(0xFFBDB7FF),
    onPrimary = Color(0xFF27204F),
    primaryContainer = Color(0xFF3E3871),
    onPrimaryContainer = Color(0xFFE9E5FF),
    secondary = Color(0xFFAFCFC4),
    onSecondary = Color(0xFF18312B),
    background = Color(0xFF111113),
    onBackground = Color(0xFFE8E6EE),
    surface = Color(0xFF19191D),
    onSurface = Color(0xFFE8E6EE),
    surfaceVariant = Color(0xFF28262F),
    onSurfaceVariant = Color(0xFFC9C4D2),
    outline = Color(0xFF777281),
    outlineVariant = Color(0xFF393640),
    error = Color(0xFFFFB4AB),
    onError = Color(0xFF690005),
)

private val TwoSecondTypography = Typography(
    displayLarge = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Bold,
        fontSize = 64.sp,
        lineHeight = 68.sp,
        letterSpacing = 0.sp,
    ),
    headlineSmall = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 24.sp,
        lineHeight = 30.sp,
        letterSpacing = 0.sp,
    ),
    titleLarge = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 24.sp,
        lineHeight = 30.sp,
        letterSpacing = 0.sp,
    ),
    titleMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Medium,
        fontSize = 17.sp,
        lineHeight = 23.sp,
        letterSpacing = 0.sp,
    ),
    bodyLarge = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 16.sp,
        lineHeight = 23.sp,
        letterSpacing = 0.sp,
    ),
    bodyMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 14.sp,
        lineHeight = 21.sp,
        letterSpacing = 0.sp,
    ),
    bodySmall = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 12.sp,
        lineHeight = 17.sp,
        letterSpacing = 0.sp,
    ),
    labelLarge = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 13.sp,
        lineHeight = 18.sp,
        letterSpacing = 0.sp,
    ),
    labelMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Medium,
        fontSize = 12.sp,
        lineHeight = 16.sp,
        letterSpacing = 0.sp,
    ),
)

@Composable
fun TwoSecondTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkScheme else LightScheme,
        typography = TwoSecondTypography,
        content = content,
    )
}
