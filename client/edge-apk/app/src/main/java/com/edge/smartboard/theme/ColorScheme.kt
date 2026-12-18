package com.edge.smartboard.theme

import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color

// Calm schemes in the college colours (Color.kt BRAND_*: deep green, gold used sparingly), grey surfaces, status colours only for status.

val EdgeDarkColorScheme = darkColorScheme(
    primary              = DarkAccent,
    onPrimary            = Color.White,
    primaryContainer     = Color(BRAND_CONTAINER_DARK),
    onPrimaryContainer   = Color(BRAND_ON_CONTAINER_DARK),

    secondary            = Color(BRAND_GOLD),
    onSecondary          = Color(BRAND_HEADER),
    secondaryContainer   = Color(0xFF1C2E22),
    onSecondaryContainer = DarkTextPrimary,

    tertiary             = Color(0xFF3FB950),
    onTertiary           = Color(0xFF0B1510),
    tertiaryContainer    = Color(0xFF15361F),
    onTertiaryContainer  = Color(0xFFA6E3B0),

    background           = DarkBackgroundColor,
    onBackground         = DarkTextPrimary,

    surface              = DarkSurfaceColor,
    onSurface            = DarkTextPrimary,
    surfaceVariant       = DarkCardColor,
    onSurfaceVariant     = DarkTextSecondary,
    surfaceContainer     = DarkSurfaceColor,
    surfaceContainerHigh = DarkCardColor,

    error                = Color(0xFFF85149),
    onError              = Color.White,
    errorContainer       = Color(0xFF3D1517),
    onErrorContainer     = Color(0xFFFFB4AE),

    outline              = Color(0xFF33503D),
    outlineVariant       = DarkGlassBorder,

    inverseSurface       = DarkTextPrimary,
    inverseOnSurface     = DarkBackgroundColor,
    inversePrimary       = LightNeonBlue,

    scrim                = Color(0xCC000000),
    surfaceTint          = Color.Transparent,
)

val EdgeLightColorScheme = lightColorScheme(
    primary              = LightNeonBlue,
    onPrimary            = Color.White,
    primaryContainer     = Color(BRAND_CONTAINER_LIGHT),
    onPrimaryContainer   = Color(BRAND_ON_CONTAINER_LIGHT),

    secondary            = Color(BRAND_GOLD_TEXT_LIGHT),
    onSecondary          = Color.White,
    secondaryContainer   = LightCardAlt,
    onSecondaryContainer = LightTextPrimary,

    tertiary             = LightEmerald,
    onTertiary           = Color.White,
    tertiaryContainer    = Color(0xFFDAF5E0),
    onTertiaryContainer  = Color(0xFF0B4A1F),

    background           = LightBackground,
    onBackground         = LightTextPrimary,

    surface              = LightSurface,
    onSurface            = LightTextPrimary,
    surfaceVariant       = LightCard,
    onSurfaceVariant     = LightTextSecondary,
    surfaceContainer     = LightSurface,
    surfaceContainerHigh = LightCardAlt,

    error                = Color(0xFFCF222E),
    onError              = Color.White,
    errorContainer       = Color(0xFFFFE2E0),
    onErrorContainer     = Color(0xFF82071E),

    outline              = Color(0xFFBFCDBF),
    outlineVariant       = LightGlassBorder,

    inverseSurface       = LightTextPrimary,
    inverseOnSurface     = LightBackground,
    inversePrimary       = DarkAccent,

    scrim                = Color(0x99000000),
    surfaceTint          = Color.Transparent,
)
