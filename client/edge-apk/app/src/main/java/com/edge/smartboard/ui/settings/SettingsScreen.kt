package com.edge.smartboard.ui.settings

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.theme.*
import com.edge.smartboard.theme.LocalThemeManager
import com.edge.smartboard.theme.ThemeMode
import com.edge.smartboard.ui.dashboard.GlassCard
import com.edge.smartboard.ui.dashboard.SectionHeader
import com.edge.smartboard.models.UserInfo
import com.edge.smartboard.viewmodel.AuthViewModel
import com.edge.smartboard.viewmodel.SettingsViewModel

@Composable
fun SettingsScreen(
    onLogout: () -> Unit,
    onOpenAdmin: () -> Unit = {},
    authViewModel: AuthViewModel = hiltViewModel(),
    settingsViewModel: SettingsViewModel = hiltViewModel()
) {
    val savedUrl by authViewModel.serverUrl.collectAsStateWithLifecycle()
    var serverUrl       by remember(savedUrl) { mutableStateOf(savedUrl) }
    val user            by settingsViewModel.currentUser.collectAsStateWithLifecycle()
    val captureRes      by settingsViewModel.quality.collectAsStateWithLifecycle()
    val captureFps      by settingsViewModel.fps.collectAsStateWithLifecycle()
    val wifiOnly        by settingsViewModel.wifiOnly.collectAsStateWithLifecycle()
    val localBytes      by settingsViewModel.localBytes.collectAsStateWithLifecycle()
    val message         by settingsViewModel.message.collectAsStateWithLifecycle()
    var showAbout       by remember { mutableStateOf(false) }
    var showPassword    by remember { mutableStateOf(false) }
    var confirmDelete   by remember { mutableStateOf(false) }

    val themeManager   = LocalThemeManager.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background)
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        Text(
            "Settings",
            style = MaterialTheme.typography.headlineMedium,
            color = MaterialTheme.colorScheme.onBackground,
            fontWeight = FontWeight.Bold
        )

        // Profile card
        ProfileCard(user)

        message?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = NeonBlue)
        }

        // Account
        SectionHeader("Account")
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SettingsRow(Icons.Default.Lock, "Change password", "Set a new password for this login", NeonBlue) { showPassword = true }
                if (user?.role == "admin") {
                    SettingsRow(Icons.Default.AdminPanelSettings, "Admin dashboard",
                        "School statistics and teacher accounts", NeonPurple) { onOpenAdmin() }
                }
            }
        }

        // Server: built into the app; changing it is an advanced option
        SectionHeader("Server")
        var editServer by remember { mutableStateOf(false) }
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Dns, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(
                            savedUrl.ifBlank { com.edge.smartboard.BuildConfig.BASE_URL },
                            color = MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.bodyMedium
                        )
                        Text(
                            if (savedUrl.isBlank()) "Built into the app. The banner at the top shows when it can't be reached."
                            else "Custom address (overrides the built-in one).",
                            color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelSmall
                        )
                    }
                    TextButton(onClick = { editServer = !editServer }) { Text(if (editServer) "Close" else "Change") }
                }
                if (editServer) {
                    OutlinedTextField(
                        value = serverUrl,
                        onValueChange = { serverUrl = it },
                        label = { Text("Server address, e.g. http://192.168.1.10:8000/") },
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(12.dp),
                        singleLine = true
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { authViewModel.saveServerUrl(serverUrl); editServer = false }, enabled = serverUrl.isNotBlank()) { Text("Save") }
                        if (savedUrl.isNotBlank()) {
                            OutlinedButton(onClick = { authViewModel.saveServerUrl(""); serverUrl = ""; editServer = false }) {
                                Text("Use built-in address")
                            }
                        }
                    }
                }
            }
        }

        // Capture settings
        SectionHeader("Capture Settings")
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text("Frames checked per second: $captureFps (only frames where the board changed are kept)",
                    style = MaterialTheme.typography.bodyMedium, color = TextPrimary)
                Slider(
                    value = captureFps.toFloat(),
                    onValueChange = { settingsViewModel.setFps(Math.round(it)) },
                    valueRange = 1f..5f,
                    steps = 3,
                    colors = SliderDefaults.colors(
                        thumbColor = NeonBlue,
                        activeTrackColor = NeonBlue,
                        inactiveTrackColor = CardDarker
                    )
                )
                Text("Capture resolution", style = MaterialTheme.typography.bodyMedium, color = TextPrimary)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("720p", "1080p", "Native").forEach { res ->
                        FilterChip(
                            selected = captureRes == res,
                            onClick  = { settingsViewModel.setQuality(res) },
                            label    = { Text(res) },
                            colors   = FilterChipDefaults.filterChipColors(
                                selectedContainerColor = NeonBlue,
                                selectedLabelColor = TextOnNeon
                            )
                        )
                    }
                }
                Text("Applies to the next recording. Higher resolution reads small board text better but uploads more data.",
                    style = MaterialTheme.typography.labelSmall, color = TextSecondary)
            }
        }

        // Theme
        SectionHeader("Appearance")
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Theme", style = MaterialTheme.typography.titleSmall, color = TextSecondary)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(
                        "Dark"  to ThemeMode.DARK,
                        "Light" to ThemeMode.LIGHT,
                        "Auto"  to ThemeMode.AUTO
                    ).forEach { (label, mode) ->
                        FilterChip(
                            selected = themeManager.mode == mode,
                            onClick  = { themeManager.mode = mode },
                            label    = { Text(label) },
                            colors   = FilterChipDefaults.filterChipColors(
                                selectedContainerColor = NeonPurple,
                                selectedLabelColor = TextPrimary
                            )
                        )
                    }
                }
            }
        }

        // Upload options
        SectionHeader("Upload")
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(4.dp)) {
                ToggleRow("Upload on Wi-Fi only", "Wait for Wi-Fi or Ethernet before sending recordings (applies to new recordings)", wifiOnly) {
                    settingsViewModel.setWifiOnly(it)
                }
            }
        }

        // Storage
        SectionHeader("Storage")
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SettingsRow(Icons.Default.Storage, "Recordings on this board",
                    "%.1f MB not yet uploaded or failed (uploaded ones are removed automatically)".format(localBytes / 1024.0 / 1024.0),
                    NeonBlue) { settingsViewModel.refreshStorage() }
                SettingsRow(Icons.Default.DeleteSweep, "Delete local recordings",
                    "Frees space; recordings still waiting to upload are lost", AccentRed) { confirmDelete = true }
            }
        }

        // About
        SectionHeader("About")
        GlassCard(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SettingsRow(Icons.Default.Info, "About Edge Smartboard AI", "Version 1.0.0 • Enterprise Edition", NeonBlue) { showAbout = !showAbout }
                if (showAbout) {
                    Column(modifier = Modifier.padding(start = 32.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("Edge Smartboard AI", color = NeonBlue, fontWeight = FontWeight.Bold)
                        Text("Built with Jetpack Compose + MVVM", color = TextSecondary, style = MaterialTheme.typography.bodySmall)
                        Text("MediaProjection • WorkManager • Hilt • Retrofit", color = TextSecondary, style = MaterialTheme.typography.bodySmall)
                        Text("Server: ${savedUrl.ifBlank { "default" }}", color = TextSecondary, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }

        // Logout
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(16.dp))
                .background(AccentRed.copy(alpha = 0.1f))
                .border(1.dp, AccentRed.copy(alpha = 0.4f), RoundedCornerShape(16.dp))
                .clickable { onLogout() }
                .padding(16.dp),
            contentAlignment = Alignment.Center
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Default.Logout, null, tint = AccentRed, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
                Text("Sign Out", color = AccentRed, fontWeight = FontWeight.Bold)
            }
        }

        Spacer(Modifier.height(80.dp))
    }

    if (showPassword) {
        ChangePasswordDialog(
            onSave = { old, new -> settingsViewModel.changePassword(old, new) { ok -> if (ok) showPassword = false } },
            onDismiss = { showPassword = false }
        )
    }
    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            containerColor = SurfaceDark,
            title = { Text("Delete local recordings?", color = TextPrimary) },
            text = { Text("Recordings on this board that have not reached the server yet will be lost. Reports already on the server are kept.", color = TextSecondary) },
            confirmButton = {
                TextButton(onClick = { settingsViewModel.deleteLocalRecordings(); confirmDelete = false }) {
                    Text("Delete", color = AccentRed)
                }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancel") } }
        )
    }
}

@Composable
private fun ChangePasswordDialog(onSave: (String, String) -> Unit, onDismiss: () -> Unit) {
    var old by remember { mutableStateOf("") }
    var new by remember { mutableStateOf("") }
    var again by remember { mutableStateOf("") }
    val mismatch = again.isNotEmpty() && again != new
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = SurfaceDark,
        title = { Text("Change password", color = TextPrimary) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(old, { old = it }, label = { Text("Current password") }, singleLine = true,
                    visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
                OutlinedTextField(new, { new = it }, label = { Text("New password (min 6)") }, singleLine = true,
                    visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
                OutlinedTextField(again, { again = it }, label = { Text("Repeat new password") }, singleLine = true,
                    isError = mismatch,
                    visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
            }
        },
        confirmButton = {
            Button(enabled = old.isNotEmpty() && new.length >= 6 && new == again, onClick = { onSave(old, new) }) {
                Text("Save")
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
fun ProfileCard(user: UserInfo?) {
    GlassCard(
        modifier = Modifier.fillMaxWidth(),
        borderColor = NeonBlue.copy(alpha = 0.3f)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .background(Brush.linearGradient(listOf(NeonBlue.copy(0.05f), NeonPurple.copy(0.05f))))
                .padding(20.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                modifier = Modifier
                    .size(64.dp)
                    .clip(CircleShape)
                    .background(Brush.linearGradient(listOf(NeonBlue, NeonPurple))),
                contentAlignment = Alignment.Center
            ) {
                Icon(Icons.Default.Person, null, tint = Color.White, modifier = Modifier.size(36.dp))
            }
            Spacer(Modifier.width(16.dp))
            Column {
                Text(user?.name ?: "Not signed in", style = MaterialTheme.typography.titleMedium, color = TextPrimary, fontWeight = FontWeight.Bold)
                Text(
                    listOfNotNull(user?.email, user?.subject?.takeIf { it.isNotBlank() }, user?.school?.takeIf { it.isNotBlank() })
                        .joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = TextSecondary
                )
                Box(
                    modifier = Modifier
                        .padding(top = 4.dp)
                        .clip(RoundedCornerShape(4.dp))
                        .background(NeonPurple.copy(0.2f))
                        .border(1.dp, NeonPurple.copy(0.4f), RoundedCornerShape(4.dp))
                        .padding(horizontal = 6.dp, vertical = 2.dp)
                ) {
                    Text((user?.role ?: "").uppercase(), style = MaterialTheme.typography.labelSmall, color = NeonPurple, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

@Composable
fun ToggleRow(title: String, subtitle: String, checked: Boolean, onChecked: (Boolean) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = TextPrimary)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = TextSecondary)
        }
        Switch(
            checked = checked,
            onCheckedChange = onChecked,
            colors = SwitchDefaults.colors(
                checkedThumbColor = NeonBlue,
                checkedTrackColor = NeonBlue.copy(alpha = 0.3f)
            )
        )
    }
}

@Composable
fun SettingsRow(
    icon: ImageVector,
    title: String,
    subtitle: String,
    iconColor: Color = NeonBlue,
    onClick: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable { onClick() },
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(
            modifier = Modifier
                .size(40.dp)
                .clip(RoundedCornerShape(10.dp))
                .background(iconColor.copy(alpha = 0.15f)),
            contentAlignment = Alignment.Center
        ) {
            Icon(icon, null, tint = iconColor, modifier = Modifier.size(20.dp))
        }
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = TextPrimary)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = TextSecondary)
        }
        Icon(Icons.Default.ChevronRight, null, tint = TextDisabled)
    }
}

@Composable
fun neonTextFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = NeonBlue,
    unfocusedBorderColor = GlassBorder,
    focusedTextColor = TextPrimary,
    unfocusedTextColor = TextPrimary,
    cursorColor = NeonBlue,
    focusedContainerColor = GlassWhite,
    unfocusedContainerColor = GlassWhite
)
