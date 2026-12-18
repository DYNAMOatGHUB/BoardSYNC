package com.edge.smartboard.theme

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color

/**
 * Which palette the theme-aware colours below return. EdgeSmartboardTheme keeps it in step with the
 * Light / Dark / System setting. It is snapshot state, so every screen that reads one of these colours
 * redraws when the theme changes (screens use these names directly instead of MaterialTheme colours).
 *
 * Design: the college colour as the one accent, neutral greys, and green / amber / red kept for status only.
 * The old names (NeonBlue, EmeraldGreen, ...) are kept so every screen picks up the new look.
 */
object AppPalette {
    var isDark by mutableStateOf(false)
}

private fun pick(dark: Long, light: Long): Color = Color(if (AppPalette.isDark) dark else light)

// ── College brand colours (Sri Shakthi website: deep green + gold) ──
// Sampled from siet.ac.in: header #053A1E, buttons #0C552E, "Apply Now" gold #F4CF40, page #F7FAF4.
// The whole app takes its accent from these values. Status colours stay separate on purpose.
/** Primary buttons, selected tab, links on light backgrounds. */
const val BRAND_PRIMARY_LIGHT: Long      = 0xFF0C552E
/** Pale green for selected tabs and icon chips on light backgrounds. */
const val BRAND_CONTAINER_LIGHT: Long    = 0xFFDCEFE2
const val BRAND_ON_CONTAINER_LIGHT: Long = 0xFF053A1E
/** The same green lifted so it reads on dark backgrounds (white text still passes on it). */
const val BRAND_PRIMARY_DARK: Long       = 0xFF2E8B57
const val BRAND_CONTAINER_DARK: Long     = 0xFF173A26
const val BRAND_ON_CONTAINER_DARK: Long  = 0xFFCDEBD7
/** The website's deep green header band (used for the app's header strip in both themes). */
const val BRAND_HEADER: Long             = 0xFF053A1E
/** The website's gold ("Apply Now" button, italic highlight words). Use on green or dark only. */
const val BRAND_GOLD: Long               = 0xFFF4CF40
/** Gold dark enough to read as text on light backgrounds. */
const val BRAND_GOLD_TEXT_LIGHT: Long    = 0xFF8A6A00

/** Theme-aware gold for highlight text: bright on dark, deep ochre on light. */
val BrandGold: Color       get() = pick(BRAND_GOLD, BRAND_GOLD_TEXT_LIGHT)
/** Fixed colours for the green header strip. */
val BrandHeader = Color(BRAND_HEADER)
val BrandGoldFill = Color(BRAND_GOLD)

// ── Accent and status (theme-aware) ───────────────────────
/** The single accent colour (buttons, links, selected tabs). */
val NeonBlue: Color       get() = pick(BRAND_PRIMARY_DARK, BRAND_PRIMARY_LIGHT)
val NeonBlueDark: Color   get() = pick(BRAND_CONTAINER_DARK, BRAND_ON_CONTAINER_LIGHT)
/** Good / success. */
val EmeraldGreen: Color   get() = pick(0xFF3FB950, 0xFF1A7F37)
val EmeraldDark: Color    get() = pick(0xFF2E8B3D, 0xFF116329)
/** Secondary accent, used sparingly (charts, avatars). */
val NeonPurple: Color     get() = pick(BRAND_GOLD, BRAND_GOLD_TEXT_LIGHT)
val NeonPurpleDark: Color get() = pick(BRAND_GOLD, BRAND_GOLD_TEXT_LIGHT)
/** Warning / attention. */
val AccentGold: Color     get() = pick(0xFFD29922, 0xFF9A6700)
/** Error / recording. */
val AccentRed: Color      get() = pick(0xFFF85149, 0xFFCF222E)
val AccentOrange: Color   get() = pick(0xFFDB6D28, 0xFFBC4C00)

// ── Fixed dark palette (used by the dark colour scheme) ───
val DarkBackgroundColor = Color(0xFF0B1510)
val DarkSurfaceColor    = Color(0xFF0F1C14)
val DarkCardColor       = Color(0xFF13241A)
val DarkCardDarkerColor = Color(0xFF0E1A13)
val DarkGlassSurface    = Color(0x142E8B57)
val DarkGlassBorder     = Color(0xFF22382A)
val DarkGlassWhite      = Color(0x0DFFFFFF)
val DarkTextPrimary     = Color(0xFFE7EDE8)
val DarkTextSecondary   = Color(0xFFA3B3A8)
val DarkTextDisabled    = Color(0xFF647569)
val DarkAccent          = Color(BRAND_PRIMARY_DARK)

// ── Fixed light palette (used by the light colour scheme) ─
val LightBackground  = Color(0xFFF7FAF4)
val LightSurface     = Color(0xFFFFFFFF)
val LightCard        = Color(0xFFFFFFFF)
val LightCardAlt     = Color(0xFFEEF4EC)

val LightTextPrimary   = Color(0xFF14231A)
val LightTextSecondary = Color(0xFF4F5F55)
val LightTextDisabled  = Color(0xFF8A988F)

val LightNeonBlue    = Color(BRAND_PRIMARY_LIGHT)
val LightNeonPurple  = Color(BRAND_GOLD_TEXT_LIGHT)
val LightEmerald     = Color(0xFF1A7F37)

val LightGlassBorder  = Color(0xFFDCE6DA)
val LightGlassSurface = Color(0x0F0C552E)

// ── Theme-aware surfaces ──────────────────────────────────
val BackgroundDark: Color get() = if (AppPalette.isDark) DarkBackgroundColor else LightBackground
val SurfaceDark: Color    get() = if (AppPalette.isDark) DarkSurfaceColor else LightSurface
val CardDark: Color       get() = if (AppPalette.isDark) DarkCardColor else LightCard
val CardDarker: Color     get() = if (AppPalette.isDark) DarkCardDarkerColor else LightCardAlt

// ── Borders / tints (the old "glass" names) ───────────────
val GlassSurface: Color get() = if (AppPalette.isDark) DarkGlassSurface else LightGlassSurface
val GlassBorder: Color  get() = if (AppPalette.isDark) DarkGlassBorder else LightGlassBorder
val GlassWhite: Color   get() = if (AppPalette.isDark) DarkGlassWhite else Color(0x0D000000)

// ── Text ──────────────────────────────────────────────────
val TextPrimary: Color   get() = if (AppPalette.isDark) DarkTextPrimary else LightTextPrimary
val TextSecondary: Color get() = if (AppPalette.isDark) DarkTextSecondary else LightTextSecondary
val TextDisabled: Color  get() = if (AppPalette.isDark) DarkTextDisabled else LightTextDisabled
/** Text on an accent-coloured button. */
val TextOnNeon = Color(0xFFFFFFFF)

// ── Status ────────────────────────────────────────────────
val StatusOnline: Color  get() = EmeraldGreen
val StatusIdle: Color    get() = AccentGold
val StatusError: Color   get() = AccentRed
val StatusWarning: Color get() = AccentOrange

// ── Gradient stops: kept for old code, now a quiet single-hue blend ──
val GradientStart: Color get() = NeonBlue
val GradientMid: Color   get() = NeonBlueDark
val GradientEnd: Color   get() = NeonBlue
