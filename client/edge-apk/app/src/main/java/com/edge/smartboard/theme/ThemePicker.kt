package com.edge.smartboard.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DarkMode
import androidx.compose.material.icons.filled.LightMode
import androidx.compose.material.icons.filled.PhoneAndroid
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Light / Dark / System choice as one segmented control. Saved by MainActivity between launches. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ThemePicker(modifier: Modifier = Modifier) {
    val themeManager = LocalThemeManager.current
    val options = listOf(
        Triple("Light", ThemeMode.LIGHT, Icons.Default.LightMode),
        Triple("Dark", ThemeMode.DARK, Icons.Default.DarkMode),
        Triple("System", ThemeMode.AUTO, Icons.Default.PhoneAndroid),
    )
    SingleChoiceSegmentedButtonRow(modifier.fillMaxWidth()) {
        options.forEachIndexed { i, (label, mode, icon) ->
            SegmentedButton(
                selected = themeManager.mode == mode,
                onClick = { themeManager.mode = mode },
                shape = SegmentedButtonDefaults.itemShape(index = i, count = options.size),
                icon = {}
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(icon, null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(label)
                }
            }
        }
    }
}

/** One-tap switch between light and dark, for top bars. */
@Composable
fun ThemeToggleButton(tint: androidx.compose.ui.graphics.Color = androidx.compose.ui.graphics.Color.Unspecified) {
    val themeManager = LocalThemeManager.current
    val dark = themeManager.isDark(isSystemInDarkTheme())
    IconButton(onClick = { themeManager.mode = if (dark) ThemeMode.LIGHT else ThemeMode.DARK }) {
        Icon(
            if (dark) Icons.Default.LightMode else Icons.Default.DarkMode,
            contentDescription = if (dark) "Switch to light theme" else "Switch to dark theme",
            tint = if (tint == androidx.compose.ui.graphics.Color.Unspecified) MaterialTheme.colorScheme.onSurfaceVariant else tint
        )
    }
}
