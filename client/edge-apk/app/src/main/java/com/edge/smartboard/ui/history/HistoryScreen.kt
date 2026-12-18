package com.edge.smartboard.ui.history

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.models.*
import com.edge.smartboard.theme.*
import com.edge.smartboard.ui.dashboard.GlassCard
import com.edge.smartboard.ui.dashboard.SectionHeader
import com.edge.smartboard.viewmodel.SessionViewModel
import java.text.SimpleDateFormat
import java.util.*

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HistoryScreen(
    onSessionClick: (String) -> Unit,
    viewModel: SessionViewModel = hiltViewModel()
) {
    val sessions by viewModel.serverSessions.collectAsStateWithLifecycle()
    val loading by viewModel.sessionsLoading.collectAsStateWithLifecycle()
    val error by viewModel.sessionsError.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { viewModel.refreshServerSessions() }
    var searchQuery by remember { mutableStateOf("") }
    var sortBy by remember { mutableStateOf("Date") }
    var filterStatus by remember { mutableStateOf<SessionStatus?>(null) }

    val filtered = sessions.filter { s ->
        (searchQuery.isEmpty() ||
                s.teacherName.contains(searchQuery, ignoreCase = true) ||
                s.subject.contains(searchQuery, ignoreCase = true)) &&
                (filterStatus == null || s.status == filterStatus)
    }.let { list ->
        when (sortBy) {
            "Score"    -> list.sortedByDescending { it.score }
            "Duration" -> list.sortedByDescending { it.durationSeconds }
            else       -> list.sortedByDescending { it.date }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background)
    ) {
        // Header + search
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    "Session History",
                    style = MaterialTheme.typography.headlineMedium,
                    color = MaterialTheme.colorScheme.onBackground,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.weight(1f)
                )
                if (loading) {
                    CircularProgressIndicator(modifier = Modifier.size(24.dp), strokeWidth = 2.dp)
                } else {
                    IconButton(onClick = viewModel::refreshServerSessions) {
                        Icon(Icons.Default.Refresh, "Refresh", tint = MaterialTheme.colorScheme.primary)
                    }
                }
            }
            error?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = AccentRed)
            }

            // Search bar
            OutlinedTextField(
                value = searchQuery,
                onValueChange = { searchQuery = it },
                placeholder = { Text("Search by teacher, subject...") },
                leadingIcon = { Icon(Icons.Default.Search, null, tint = MaterialTheme.colorScheme.primary) },
                trailingIcon = if (searchQuery.isNotEmpty()) {
                    { IconButton({ searchQuery = "" }) { Icon(Icons.Default.Clear, null, tint = MaterialTheme.colorScheme.onSurfaceVariant) } }
                } else null,
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(16.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor   = MaterialTheme.colorScheme.primary,
                    unfocusedBorderColor = MaterialTheme.colorScheme.outline,
                    focusedTextColor     = MaterialTheme.colorScheme.onSurface,
                    unfocusedTextColor   = MaterialTheme.colorScheme.onSurface,
                    cursorColor          = MaterialTheme.colorScheme.primary
                ),
                singleLine = true
            )

            // Sort + Filter chips
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("Date", "Score", "Duration").forEach { sort ->
                    FilterChip(
                        selected = sortBy == sort,
                        onClick  = { sortBy = sort },
                        label    = { Text(sort) },
                        colors   = FilterChipDefaults.filterChipColors(
                            selectedContainerColor = MaterialTheme.colorScheme.primary,
                            selectedLabelColor     = MaterialTheme.colorScheme.onPrimary
                        )
                    )
                }
            }
        }

        // Summary
        if (sessions.isNotEmpty()) {
            Row(
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    "${filtered.size} session(s) found",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }

        // Session list
        if (filtered.isEmpty()) {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Default.VideoLibrary, null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(64.dp))
                    Spacer(Modifier.height(16.dp))
                    Text(if (loading) "Loading..." else "No sessions found", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("Recordings appear here once they reach the server. Tap one to open its report.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
                }
            }
        } else {
            LazyColumn(
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.fillMaxSize()
            ) {
                items(filtered) { session ->
                    SessionCard(session, onClick = { onSessionClick(session.sessionId) })
                }
                item { Spacer(Modifier.height(80.dp)) }
            }
        }
    }
}

@Composable
fun SessionCard(session: Session, onClick: () -> Unit) {
    val statusColor = when (session.status) {
        SessionStatus.COMPLETED  -> EmeraldGreen
        SessionStatus.UPLOADING  -> NeonBlue
        SessionStatus.PROCESSING -> AccentGold
        SessionStatus.FAILED     -> AccentRed
        SessionStatus.UPLOADED   -> NeonPurple
        else                     -> TextDisabled
    }

    GlassCard(
        modifier = Modifier
            .fillMaxWidth()
            .clickable { onClick() },
        borderColor = statusColor.copy(alpha = 0.4f)
    ) {
        Row(
            modifier = Modifier.padding(16.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // Score ring: the lecture's score in its band colour (grey dash until a report exists)
            HistoryScoreRing(if (session.status == SessionStatus.COMPLETED) session.score else null)

            Spacer(Modifier.width(12.dp))

            Column(modifier = Modifier.weight(1f)) {
                Text(session.teacherName, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Bold)
                Text(
                    listOf(session.subject, session.classRoom).filter { it.isNotBlank() }.joinToString(" • "),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Text(
                    SimpleDateFormat("dd MMM yyyy, HH:mm", Locale.getDefault()).format(Date(session.date)),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            Column(horizontalAlignment = Alignment.End) {
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .background(statusColor.copy(alpha = 0.15f))
                        .border(1.dp, statusColor.copy(alpha = 0.4f), RoundedCornerShape(6.dp))
                        .padding(horizontal = 8.dp, vertical = 3.dp)
                ) {
                    Text(
                        when (session.status) {
                            SessionStatus.COMPLETED  -> "Report ready"
                            SessionStatus.PROCESSING -> "Analysing"
                            SessionStatus.UPLOADING  -> "Uploading"
                            SessionStatus.UPLOADED   -> "Uploaded"
                            SessionStatus.FAILED     -> "Failed"
                            else -> session.status.name.lowercase().replaceFirstChar { it.uppercase() }
                        },
                        style = MaterialTheme.typography.labelSmall,
                        color = statusColor,
                        fontWeight = FontWeight.Bold
                    )
                }
                Spacer(Modifier.height(4.dp))
                val mins = session.durationSeconds / 60
                val secs = session.durationSeconds % 60
                Text(
                    "%02d:%02d".format(mins, secs),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}

@Composable
private fun HistoryScoreRing(score: Float?) {
    val color = when {
        score == null -> TextDisabled
        score >= 65f  -> Color(0xFF0AAC23)
        score >= 50f  -> Color(0xFFE6A100)
        else          -> Color(0xFFDC3C3D)
    }
    val track = CardDarker
    Box(Modifier.size(54.dp), contentAlignment = Alignment.Center) {
        androidx.compose.foundation.Canvas(Modifier.fillMaxSize()) {
            val w = 5.dp.toPx()
            val inset = w / 2
            val arcSize = androidx.compose.ui.geometry.Size(size.width - w, size.height - w)
            val topLeft = androidx.compose.ui.geometry.Offset(inset, inset)
            drawArc(track, -90f, 360f, false, topLeft, arcSize, style = androidx.compose.ui.graphics.drawscope.Stroke(w))
            if (score != null && score > 0f) drawArc(color, -90f, 360f * (score.coerceAtMost(100f) / 100f), false, topLeft, arcSize,
                style = androidx.compose.ui.graphics.drawscope.Stroke(w, cap = StrokeCap.Round))
        }
        Text(score?.let { "${it.toInt()}" } ?: "–", color = TextPrimary, fontWeight = FontWeight.Bold,
            style = MaterialTheme.typography.titleSmall)
    }
}
