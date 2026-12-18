package com.edge.smartboard.ui.capture

import android.Manifest
import android.app.Activity
import android.content.Context
import android.media.projection.MediaProjectionManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.School
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.models.CatalogSubject
import com.edge.smartboard.theme.*
import com.edge.smartboard.viewmodel.CaptureViewModel

/**
 * The only screen of the app after signing in: choose what is about to be taught (all drop-downs set up by the
 * administrator), then record the lecture or upload a video that was already recorded.
 */
@Composable
fun CaptureScreen(
    onSignOut: () -> Unit,
    viewModel: CaptureViewModel = hiltViewModel()
) {
    val state by viewModel.recordingState.collectAsStateWithLifecycle()
    val uploadStatus by viewModel.uploadStatus.collectAsStateWithLifecycle()
    val user by viewModel.user.collectAsStateWithLifecycle()
    val catalog by viewModel.catalog.collectAsStateWithLifecycle()
    val catalogError by viewModel.catalogError.collectAsStateWithLifecycle()
    val form by viewModel.form.collectAsStateWithLifecycle()
    val passwordMessage by viewModel.passwordMessage.collectAsStateWithLifecycle()
    val context = LocalContext.current

    val subject: CatalogSubject? = catalog?.subjects?.firstOrNull { it.id == form.subjectId }
    val ready = viewModel.isFormComplete()
    val mustChange = user?.mustChangePassword == true
    var showPassword by remember { mutableStateOf(false) }

    val projectionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            result.data?.let { data ->
                viewModel.onProjectionGranted(result.resultCode, data)
                viewModel.startRecording()
                // Step aside so the board shows the whiteboard, not this screen: otherwise the
                // recording is minutes of BoardSYNC's own page. Stop from the notification or reopen the app.
                android.widget.Toast.makeText(
                    context,
                    "Recording started. Use your whiteboard; stop from the notification or reopen BoardSYNC.",
                    android.widget.Toast.LENGTH_LONG
                ).show()
                (context as? Activity)?.moveTaskToBack(true)
            }
        }
    }

    // Microphone (lecture audio) and notifications (recording / upload progress) are asked for
    // before the screen-capture prompt. Capture still starts if they are refused: frames only.
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) {
        val mgr = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        projectionLauncher.launch(mgr.createScreenCaptureIntent())
    }
    val neededPermissions = buildList {
        add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) add(Manifest.permission.POST_NOTIFICATIONS)
    }.toTypedArray()

    // A video (or audio) file that was recorded earlier
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) viewModel.uploadRecording(uri)
    }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TopBar(name = user?.name.orEmpty(), onPassword = { showPassword = true }, onSignOut = onSignOut)

        when {
            user != null && user?.role != "teacher" -> CenterMessage(
                "This app is for staff.",
                "Administrators and heads of department sign in on the website.",
                actionLabel = "Sign out", onAction = onSignOut
            )

            state.isRecording -> RecordingPanel(
                title = listOfNotNull(subject?.name, subject?.topics?.firstOrNull { it.id == form.topicId }?.name)
                    .joinToString(" \u00B7 "),
                seconds = state.durationSeconds,
                onStop = { viewModel.stopRecording() }
            )

            catalogError != null -> CenterMessage(
                "Could not load your subjects", catalogError.orEmpty(),
                actionLabel = "Try again", onAction = { viewModel.loadCatalog() }
            )

            catalog == null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }

            catalog!!.subjects.isEmpty() -> CenterMessage(
                "No subjects are assigned to you yet.",
                "Ask your administrator to add the subjects you teach, then try again.",
                actionLabel = "Try again", onAction = { viewModel.loadCatalog() }
            )

            else -> Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)
            ) {
                Text("Record a lecture", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                Text(
                    "Choose what you are about to teach. The lecture is checked against the reference material stored for that subject.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant
                )

                SelectField(
                    label = "Subject *",
                    value = subject?.let { it.name + (it.yearLabel?.let { y -> " \u00B7 $y" } ?: "") }.orEmpty(),
                    options = catalog!!.subjects.map { Triple(it.id, it.name, listOfNotNull(it.department, it.yearLabel).joinToString(" \u00B7 ")) },
                    onSelect = { viewModel.selectSubject(it) }
                )

                if (subject != null) {
                    // Department and year come from the subject: shown, never typed.
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        subject.department?.takeIf { it.isNotBlank() }?.let { InfoChip(it) }
                        subject.yearLabel?.takeIf { it.isNotBlank() }?.let { InfoChip(it) }
                        subject.code?.takeIf { it.isNotBlank() }?.let { InfoChip(it) }
                    }
                    if (subject.topics.isNotEmpty()) {
                        SelectField(
                            label = "Topic of this lecture *",
                            value = subject.topics.firstOrNull { it.id == form.topicId }?.name.orEmpty(),
                            options = subject.topics.map { Triple(it.id, it.name, "") },
                            onSelect = { viewModel.selectTopic(it) }
                        )
                    }
                }

                if (catalog!!.classrooms.isNotEmpty()) {
                    SelectField(
                        label = "Class / room *",
                        value = form.classRoom,
                        options = catalog!!.classrooms.map { Triple(it, it, "") },
                        onSelect = { viewModel.selectClass(it) }
                    )
                }

                if (subject != null) {
                    Text(
                        if (subject.hasReference) "\uD83D\uDCDA Reference material is stored for this subject. Your lecture will be compared with it."
                        else "No reference material is stored for this subject yet, so the lecture is judged on its own content.",
                        style = MaterialTheme.typography.bodySmall,
                        color = if (subject.hasReference) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }

                Spacer(Modifier.height(4.dp))
                Button(
                    enabled = ready,
                    onClick = { permissionLauncher.launch(neededPermissions) },
                    modifier = Modifier.fillMaxWidth().height(60.dp),
                    shape = RoundedCornerShape(14.dp)
                ) {
                    Icon(Icons.Default.PlayArrow, contentDescription = null)
                    Spacer(Modifier.width(10.dp))
                    Text("Start recording", fontWeight = FontWeight.Bold)
                }
                OutlinedButton(
                    enabled = ready,
                    onClick = { filePicker.launch(arrayOf("video/*", "audio/*")) },
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                    shape = RoundedCornerShape(14.dp)
                ) {
                    Icon(Icons.Default.UploadFile, contentDescription = null)
                    Spacer(Modifier.width(10.dp))
                    Text("Upload a recorded video")
                }
                if (!ready) {
                    Text(
                        "Choose every item above to continue.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }

                uploadStatus?.let { status ->
                    Text(
                        status,
                        style = MaterialTheme.typography.bodyMedium,
                        color = when {
                            status.startsWith("Uploaded") -> EmeraldGreen
                            status.contains("failed", ignoreCase = true) ||
                                status.contains("could not", ignoreCase = true) ||
                                status.startsWith("Nothing") -> AccentRed
                            else -> MaterialTheme.colorScheme.onSurfaceVariant
                        }
                    )
                }
            }
        }
    }

    // First sign-in with a password the admin chose: it must be replaced before anything else.
    if (showPassword || mustChange) {
        PasswordDialog(
            forced = mustChange,
            error = passwordMessage,
            onDismiss = { showPassword = false; viewModel.clearPasswordMessage() },
            onSave = { old, new -> viewModel.changePassword(old, new) { ok -> if (ok) showPassword = false } }
        )
    }
}

@Composable
private fun TopBar(name: String, onPassword: () -> Unit, onSignOut: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Surface(color = BrandHeader, modifier = Modifier.fillMaxWidth()) {
        Row(
            Modifier.statusBarsPadding().padding(start = 16.dp, end = 4.dp, top = 10.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                Modifier.size(34.dp).clip(RoundedCornerShape(8.dp)).background(BrandGoldFill),
                contentAlignment = Alignment.Center
            ) { Icon(Icons.Filled.School, null, tint = BrandHeader, modifier = Modifier.size(20.dp)) }
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text("SRI SHAKTHI", style = MaterialTheme.typography.titleSmall, color = Color.White,
                    fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
                Text(if (name.isBlank()) Brand.APP else name, style = MaterialTheme.typography.labelSmall,
                    color = BrandGoldFill, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            ThemeToggleButton(tint = Color.White)
            Box {
                IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "Menu", tint = Color.White) }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Change password") }, onClick = { menu = false; onPassword() })
                    DropdownMenuItem(text = { Text("Sign out") }, onClick = { menu = false; onSignOut() })
                }
            }
        }
    }
}

/** A drop-down: tapping the field opens a list of (id, label, small caption). The text is never typed. */
@Composable
private fun SelectField(
    label: String,
    value: String,
    options: List<Triple<String, String, String>>,
    onSelect: (String) -> Unit
) {
    var open by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth()) {
        OutlinedTextField(
            value = value,
            onValueChange = {},
            readOnly = true,
            label = { Text(label) },
            placeholder = { Text("Choose\u2026") },
            trailingIcon = { Icon(Icons.Default.ArrowDropDown, contentDescription = null) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        // Transparent layer over the field so a tap anywhere opens the list
        Box(Modifier.matchParentSize().clickable { open = true })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }, modifier = Modifier.fillMaxWidth(0.9f)) {
            options.forEach { (id, text, caption) ->
                DropdownMenuItem(
                    text = {
                        Column {
                            Text(text, fontWeight = FontWeight.Medium)
                            if (caption.isNotBlank()) Text(caption, style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    },
                    onClick = { open = false; onSelect(id) }
                )
            }
        }
    }
}

@Composable
private fun InfoChip(text: String) {
    Surface(
        shape = RoundedCornerShape(20.dp),
        color = MaterialTheme.colorScheme.surfaceVariant,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)
    ) {
        Text(text, modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
            style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun RecordingPanel(title: String, seconds: Long, onStop: () -> Unit) {
    Column(
        Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center
    ) {
        Text(title, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onBackground)
        Spacer(Modifier.height(12.dp))
        Text(
            "%02d:%02d:%02d".format(seconds / 3600, (seconds % 3600) / 60, seconds % 60),
            style = MaterialTheme.typography.displaySmall, color = AccentRed, fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(8.dp))
        Text("\u25CF Recording in the background", color = AccentRed, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(24.dp))
        Button(
            onClick = onStop,
            modifier = Modifier.fillMaxWidth(0.8f).height(60.dp),
            colors = ButtonDefaults.buttonColors(containerColor = AccentRed),
            shape = RoundedCornerShape(14.dp)
        ) {
            Icon(Icons.Default.Stop, contentDescription = null, tint = Color.White)
            Spacer(Modifier.width(10.dp))
            Text("Stop and upload", color = Color.White, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun CenterMessage(title: String, text: String, actionLabel: String, onAction: () -> Unit) {
    Column(
        Modifier.fillMaxSize().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center
    ) {
        Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(20.dp))
        Button(onClick = onAction) { Text(actionLabel) }
    }
}

@Composable
private fun PasswordDialog(
    forced: Boolean,
    error: String?,
    onDismiss: () -> Unit,
    onSave: (String, String) -> Unit
) {
    var old by remember { mutableStateOf("") }
    var new by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = { if (!forced) onDismiss() },
        title = { Text(if (forced) "Choose a new password" else "Change password") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (forced) Text("You are still using the password your administrator gave you. Choose your own before continuing.",
                    style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(old, { old = it }, label = { Text("Current password") }, singleLine = true,
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
                OutlinedTextField(new, { new = it }, label = { Text("New password (6+ characters)") }, singleLine = true,
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
                if (error != null) Text(error, color = AccentRed, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = { TextButton(enabled = old.isNotBlank() && new.length >= 6, onClick = { onSave(old, new) }) { Text("Save") } },
        dismissButton = { if (!forced) TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}
