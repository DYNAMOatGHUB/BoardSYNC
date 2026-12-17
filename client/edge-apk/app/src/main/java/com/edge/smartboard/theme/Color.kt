package com.edge.smartboard.theme

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color

/**
 * Which palette the theme-aware colours below return. EdgeSmartboardTheme keeps it in step with the
 * Light / Dark / Auto setting. It is snapshot state, so every screen that reads one of these colours
 * redraws when the theme changes (screens use these names directly instead of MaterialTheme colours).
 */
object AppPalette {
    var isDark by mutableStateOf(true)
}

// ── Primary Palette ──────────────────────────────────────
val NeonBlue        = Color(0xFF00B8FF)
val NeonBlueDark    = Color(0xFF0082B3)
val EmeraldGreen    = Color(0xFF00E676)
val EmeraldDark     = Color(0xFF00A152)
val NeonPurple      = Color(0xFF7C4DFF)
val NeonPurpleDark  = Color(0xFF512DA8)

// ── Fixed dark palette (used by the colour schemes) ──────
val DarkBackgroundColor = Color(0xFF050A14)
val DarkSurfaceColor    = Color(0xFF0D1826)
val DarkCardColor       = Color(0xFF111F33)
val DarkCardDarkerColor = Color(0xFF0A1422)
val DarkGlassSurface    = Color(0x1A00B8FF)
val DarkGlassBorder     = Color(0x3300B8FF)
val DarkGlassWhite      = Color(0x0DFFFFFF)
val DarkTextPrimary     = Color(0xFFE8F4FD)
val DarkTextSecondary   = Color(0xFF7A9BB5)
val DarkTextDisabled    = Color(0xFF3A5168)

// ── Theme-aware colours (dark or light, following the theme setting) ──
val BackgroundDark: Color get() = if (AppPalette.isDark) DarkBackgroundColor else LightBackground
val SurfaceDark: Color    get() = if (AppPalette.isDark) DarkSurfaceColor else LightSurface
val CardDark: Color       get() = if (AppPalette.isDark) DarkCardColor else LightCard
val CardDarker: Color     get() = if (AppPalette.isDark) DarkCardDarkerColor else LightCardAlt

// ── Glass / Overlay ───────────────────────────────────────
val GlassSurface: Color get() = if (AppPalette.isDark) DarkGlassSurface else LightGlassSurface
val GlassBorder: Color  get() = if (AppPalette.isDark) DarkGlassBorder else LightGlassBorder
val GlassWhite: Color   get() = if (AppPalette.isDark) DarkGlassWhite else Color(0x0D000000)

// ── Accent ───────────────────────────────────────────────
val AccentGold      = Color(0xFFFFD600)
val AccentRed       = Color(0xFFFF1744)
val AccentOrange    = Color(0xFFFF6D00)

// ── Text ──────────────────────────────────────────────────
val TextPrimary: Color   get() = if (AppPalette.isDark) DarkTextPrimary else LightTextPrimary
val TextSecondary: Color get() = if (AppPalette.isDark) DarkTextSecondary else LightTextSecondary
val TextDisabled: Color  get() = if (AppPalette.isDark) DarkTextDisabled else LightTextDisabled
val TextOnNeon      = Color(0xFF000814)

// ── Status ───────────────────────────────────────────────
val StatusOnline    = EmeraldGreen
val StatusIdle      = AccentGold
val StatusError     = AccentRed
val StatusWarning   = AccentOrange

// ── Gradient stops ───────────────────────────────────────
val GradientStart   = Color(0xFF00B8FF)
val GradientMid     = Color(0xFF7C4DFF)
val GradientEnd     = Color(0xFF00E676)

// ── Light Theme Palette ───────────────────────────────────
val LightBackground  = Color(0xFFF5F7FA)
val LightSurface     = Color(0xFFFFFFFF)
val LightCard        = Color(0xFFEDF1F7)
val LightCardAlt     = Color(0xFFE2E8F2)

val LightTextPrimary   = Color(0xFF0D1B2A)
val LightTextSecondary = Color(0xFF4A6080)
val LightTextDisabled  = Color(0xFFAABBCC)

val LightNeonBlue    = Color(0xFF0077CC)
val LightNeonPurple  = Color(0xFF5C35B5)
val LightEmerald     = Color(0xFF00875A)

val LightGlassBorder = Color(0x550077CC)
val LightGlassSurface = Color(0x120077CC)
