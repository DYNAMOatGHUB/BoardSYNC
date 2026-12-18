package com.edge.smartboard.ui.capture

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.theme.*
import com.edge.smartboard.viewmodel.CaptureViewModel

@Composable
fun CaptureScreen(
    viewModel: CaptureViewModel = hiltViewModel()
) {
    val state by viewModel.recordingState.collectAsStateWithLifecycle()
    val uploadStatus by viewModel.uploadStatus.collectAsStateWithLifecycle()
    val lecture by viewModel.lectureInfo.collectAsStateWithLifecycle()
    val context = LocalContext.current

    val projectionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            result.data?.let { data ->
                viewModel.onProjectionGranted(result.resultCode, data)
                viewModel.startRecording()
                // Step aside so the board shows the whiteboard, not this screen: otherwise the
                // recording is 7 minutes of BoardSYNC's own capture page. Stop from the notification
                // or by reopening the app.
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

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
        contentAlignment = Alignment.Center
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(vertical = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(20.dp)
        ) {
            Text(
                "BoardSync Active Capture",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onBackground,
                fontWeight = FontWeight.Bold
            )
            
            Text(
                "Capturing board frames and audio for AI analysis.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (!state.isRecording) {
                // Lecture details: sent with the recording so the report is filed under the right
                // teacher and subject (and the AI knows the topic to check coverage against).
                Column(
                    modifier = Modifier.fillMaxWidth(0.6f),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    LectureField("Teacher name *", lecture.teacherName) { viewModel.setLectureInfo(lecture.copy(teacherName = it)) }
                    LectureField("Subject *", lecture.subject) { viewModel.setLectureInfo(lecture.copy(subject = it)) }
                    LectureField("Topic (optional)", lecture.topic) { viewModel.setLectureInfo(lecture.copy(topic = it)) }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Box(Modifier.weight(1f)) {
                            LectureField("Class / room", lecture.classRoom) { viewModel.setLectureInfo(lecture.copy(classRoom = it)) }
                        }
                        Box(Modifier.weight(1f)) {
                            LectureField("Department", lecture.department) { viewModel.setLectureInfo(lecture.copy(department = it)) }
                        }
                    }
                }
            } else {
                Text(
                    "${lecture.teacherName} · ${lecture.subject}" + if (lecture.topic.isNotBlank()) " · ${lecture.topic}" else "",
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.onBackground
                )
                val d = state.durationSeconds
                Text(
                    "%02d:%02d:%02d".format(d / 3600, (d % 3600) / 60, d % 60),
                    style = MaterialTheme.typography.headlineSmall,
                    color = AccentRed,
                    fontWeight = FontWeight.Bold
                )
            }

            if (!state.isRecording) {
                val ready = lecture.teacherName.isNotBlank() && lecture.subject.isNotBlank()
                Button(
                    enabled = ready,
                    onClick = { permissionLauncher.launch(neededPermissions) },
                    modifier = Modifier
                        .fillMaxWidth(0.6f)
                        .height(64.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = NeonBlue),
                    shape = RoundedCornerShape(16.dp)
                ) {
                    Icon(Icons.Default.PlayArrow, contentDescription = null, tint = Color.White)
                    Spacer(Modifier.width(12.dp))
                    Text("Start recording", color = Color.White, fontWeight = FontWeight.Bold)
                }
            } else {
                Button(
                    onClick = { viewModel.stopRecording() },
                    modifier = Modifier
                        .fillMaxWidth(0.6f)
                        .height(64.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = AccentRed),
                    shape = RoundedCornerShape(16.dp)
                ) {
                    Icon(Icons.Default.Stop, contentDescription = null, tint = Color.White)
                    Spacer(Modifier.width(12.dp))
                    Text("Stop and upload", color = Color.White, fontWeight = FontWeight.Bold)
                }
                
                Spacer(modifier = Modifier.height(16.dp))
                
                Text(
                    "● Recording in background...",
                    color = AccentRed,
                    fontWeight = FontWeight.Bold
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
                    },
                    modifier = Modifier.fillMaxWidth(0.7f)
                )
            }
        }
    }
}

@Composable
private fun LectureField(label: String, value: String, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label) },
        singleLine = true,
        modifier = Modifier.fillMaxWidth()
    )
}
