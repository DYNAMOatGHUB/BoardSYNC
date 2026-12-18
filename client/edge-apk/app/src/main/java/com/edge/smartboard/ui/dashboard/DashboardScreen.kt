package com.edge.smartboard.ui.dashboard

import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.models.*
import com.edge.smartboard.theme.*
import com.edge.smartboard.viewmodel.DashboardViewModel
import com.edge.smartboard.ui.history.SessionCard
import java.text.SimpleDateFormat
import java.util.*

/**
 * Home: what a teacher needs first. A greeting, one big "Start recording" action, the latest
 * lectures with their scores, a short summary, and shortcuts. Server internals (queues, GPU)
 * moved to "Server status" so they no longer crowd the first screen.
 */
@Composable
fun DashboardScreen(
    onNavigate: (String) -> Unit,
    viewModel: DashboardViewModel = hiltViewModel()
) {
    val dashState by viewModel.dashboardState.collectAsStateWithLifecycle()
    val admin     by viewModel.adminDashboard.collectAsStateWithLifecycle()
    val notifs    by viewModel.notifications.collectAsStateWithLifecycle()
    val user      by viewModel.currentUser.collectAsStateWithLifecycle()
    val recent    by viewModel.recentSessions.collectAsStateWithLifecycle()

    Column(
        Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background)
    ) {
    CollegeBar(notifCount = dashState.notifications, onNotif = { onNavigate("notifications") })
    LazyColumn(
        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 0.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        modifier = Modifier.fillMaxSize()
    ) {
        item {
            Greeting(name = user?.name, online = dashState.networkHealthMs > 0L)
        }

        item {
            StartRecordingCard(
                recording = dashState.screenCaptureActive,
                onRecord  = { onNavigate("capture") }
            )
        }

        item { SummaryRow(admin) }

        item {
            Row(
                Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically
            ) {
                SectionHeader("Recent lectures")
                Spacer(Modifier.weight(1f))
                TextButton(onClick = { onNavigate("history") }) { Text("See all") }
            }
        }
        if (recent.isEmpty()) {
            item {
                EmptyHint(
                    icon  = Icons.Outlined.VideoLibrary,
                    title = "No lectures yet",
                    body  = "Tap Start recording before your class. The report appears here once the server has reviewed it."
                )
            }
        } else {
            items(recent, key = { it.sessionId }) { s ->
                SessionCard(s, onClick = { onNavigate("reports/${s.sessionId}") })
            }
        }

        item { SectionHeader("Shortcuts") }
        item {
            val actions = buildList {
                add(Triple("Upload audio", Icons.Outlined.Mic, "audio"))
                add(Triple("All lectures", Icons.Outlined.History, "history"))
                add(Triple("Server status", Icons.Outlined.Dns, "ai_status"))
                if (user?.role == "admin") add(Triple("Accounts", Icons.Outlined.ManageAccounts, "admin"))
            }
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                actions.chunked(2).forEach { row ->
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        row.forEach { (label, icon, route) ->
                            QuickAction(label, icon, Modifier.weight(1f)) { onNavigate(route) }
                        }
                        if (row.size == 1) Spacer(Modifier.weight(1f))
                    }
                }
            }
        }

        if (notifs.isNotEmpty()) {
            item {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    SectionHeader("Updates")
                    Spacer(Modifier.weight(1f))
                    TextButton(onClick = { onNavigate("notifications") }) { Text("See all") }
                }
            }
            item { NotificationsPreview(notifs.take(3)) }
        }
    }
    }
}

/** The college strip, styled like the deep green header of the Sri Shakthi website. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CollegeBar(notifCount: Int, onNotif: () -> Unit) {
    Surface(color = BrandHeader, modifier = Modifier.fillMaxWidth()) {
        Row(
            Modifier.padding(start = 16.dp, end = 4.dp, top = 10.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                Modifier
                    .size(34.dp)
                    .clip(RoundedCornerShape(8.dp))
                    .background(BrandGoldFill),
                contentAlignment = Alignment.Center
            ) {
                Icon(Icons.Filled.School, null, tint = BrandHeader, modifier = Modifier.size(20.dp))
            }
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text("SRI SHAKTHI", style = MaterialTheme.typography.titleSmall, color = Color.White,
                    fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
                Text(Brand.APP + " \u00B7 " + Brand.TAGLINE, style = MaterialTheme.typography.labelSmall,
                    color = BrandGoldFill, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            ThemeToggleButton(tint = Color.White)
            BadgedBox(badge = { if (notifCount > 0) Badge(containerColor = BrandGoldFill, contentColor = BrandHeader) { Text("$notifCount") } }) {
                IconButton(onClick = onNotif) {
                    Icon(Icons.Outlined.Notifications, "Updates", tint = Color.White)
                }
            }
        }
    }
}

@Composable
private fun Greeting(name: String?, online: Boolean) {
    val hour = remember { Calendar.getInstance().get(Calendar.HOUR_OF_DAY) }
    val greeting = when (hour) {
        in 5..11  -> "Good morning"
        in 12..16 -> "Good afternoon"
        else      -> "Good evening"
    }
    val today = remember { SimpleDateFormat("EEEE, d MMMM", Locale.getDefault()).format(Date()) }
    val first = name?.trim()?.substringBefore(' ').orEmpty()
    val gold = BrandGold

    Column(Modifier.fillMaxWidth().padding(top = 18.dp)) {
        // Like the website's headings: plain words with one gold serif-italic highlight.
        Text(
            buildAnnotatedString {
                append(greeting)
                if (first.isNotEmpty()) {
                    append(", ")
                    withStyle(SpanStyle(color = gold, fontFamily = FontFamily.Serif, fontStyle = FontStyle.Italic)) {
                        append(first)
                    }
                }
            },
            style = MaterialTheme.typography.headlineSmall,
            color = MaterialTheme.colorScheme.onBackground,
            fontWeight = FontWeight.SemiBold
        )
        Spacer(Modifier.height(4.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(today, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text("  \u00B7  ", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Box(Modifier.size(8.dp).clip(CircleShape).background(if (online) EmeraldGreen else AccentRed))
            Spacer(Modifier.width(6.dp))
            Text(
                if (online) "Server connected" else "Server not reachable",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun StartRecordingCard(recording: Boolean, onRecord: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Surface(
        onClick  = onRecord,
        shape    = RoundedCornerShape(16.dp),
        color    = if (recording) scheme.errorContainer else BrandHeader,
        border   = BorderStroke(1.dp, scheme.outlineVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        val fg = if (recording) scheme.onErrorContainer else Color.White
        Row(
            Modifier.padding(horizontal = 20.dp, vertical = 20.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(Modifier.weight(1f)) {
                Text(
                    if (recording) "Recording in progress" else "Start recording",
                    style = MaterialTheme.typography.titleLarge, color = fg, fontWeight = FontWeight.SemiBold
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    if (recording) "Open to stop and upload the lecture."
                    else "Records the board and your voice, then sends it for review.",
                    style = MaterialTheme.typography.bodyMedium, color = fg.copy(alpha = 0.85f)
                )
            }
            Spacer(Modifier.width(12.dp))
            Box(
                Modifier.size(52.dp).clip(CircleShape)
                    .background(if (recording) fg.copy(alpha = 0.16f) else BrandGoldFill),
                contentAlignment = Alignment.Center
            ) {
                Icon(if (recording) Icons.Filled.Stop else Icons.Filled.FiberManualRecord, null,
                    tint = if (recording) fg else BrandHeader, modifier = Modifier.size(26.dp))
            }
        }
    }
}

@Composable
private fun SummaryRow(admin: AdminDashboard) {
    GlassCard(Modifier.fillMaxWidth()) {
        Row(Modifier.padding(vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
            SummaryCell("Today", "${admin.todaySessions}", "lectures", Modifier.weight(1f))
            VerticalSeparator()
            SummaryCell("All time", "${admin.totalSessions}", "lectures", Modifier.weight(1f))
            VerticalSeparator()
            SummaryCell("Average", if (admin.totalSessions > 0) "${admin.avgTeachingScore.toInt()}" else "\u2013",
                "score / 100", Modifier.weight(1f))
        }
    }
}

@Composable
private fun SummaryCell(label: String, value: String, unit: String, modifier: Modifier) {
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.onSurface,
            fontWeight = FontWeight.SemiBold)
        Text(unit, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun VerticalSeparator() {
    Box(Modifier.width(1.dp).height(40.dp).background(MaterialTheme.colorScheme.outlineVariant))
}

/** A friendly empty state: icon, one line title, one line of help. */
@Composable
fun EmptyHint(icon: ImageVector, title: String, body: String) {
    GlassCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(32.dp))
            Spacer(Modifier.height(8.dp))
            Text(title, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurface,
                fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(4.dp))
            Text(body, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center)
        }
    }
}

@Composable
fun StatusCardsRow(dashState: DashboardState, metrics: SystemMetrics) {
    val items = listOf(
        Triple("Screen Recording", dashState.screenCaptureActive, Icons.Default.Videocam),
        Triple("Audio Recording", dashState.audioRecordingActive, Icons.Default.Mic),
        Triple("AI Processing",  dashState.aiProcessingActive,  Icons.Default.Psychology),
        Triple("Upload Queue",   dashState.uploadQueueSize > 0,  Icons.Default.CloudUpload),
    )
    LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        items(items) { (name, active, icon) ->
            StatusCard(name, active, icon)
        }
        item {
            GpuCard(metrics.gpuPercent)
        }
        item {
            NetworkCard(dashState.networkHealthMs)
        }
        item {
            SessionDurationCard(dashState.sessionDurationSeconds)
        }
    }
}

@Composable
fun StatusCard(name: String, active: Boolean, icon: ImageVector) {
    val pulse by rememberInfiniteTransition(label = "pulse").animateFloat(
        initialValue = 0.7f, targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1000), RepeatMode.Reverse),
        label = "alpha"
    )
    val color = if (active) EmeraldGreen else TextDisabled

    GlassCard(
        modifier = Modifier.width(140.dp),
        borderColor = if (active) EmeraldGreen else GlassBorder
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Box(
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .background(color.copy(alpha = 0.15f)),
                contentAlignment = Alignment.Center
            ) {
                Icon(icon, null, tint = color, modifier = Modifier.size(24.dp))
            }
            Spacer(Modifier.height(8.dp))
            Text(name, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
            Spacer(Modifier.height(4.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(color.copy(alpha = if (active) pulse else 1f))
                )
                Spacer(Modifier.width(4.dp))
                Text(
                    if (active) "ACTIVE" else "IDLE",
                    style = MaterialTheme.typography.labelSmall,
                    color = color,
                    fontWeight = FontWeight.Bold
                )
            }
        }
    }
}

@Composable
fun GpuCard(gpuPercent: Float) {
    GlassCard(modifier = Modifier.width(140.dp), borderColor = NeonPurple) {
        Column(modifier = Modifier.padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text("GPU Status", style = MaterialTheme.typography.labelSmall, color = TextSecondary)
            Spacer(Modifier.height(8.dp))
            CircularProgressIndicator(
                progress = { gpuPercent / 100f },
                color = NeonPurple,
                trackColor = NeonPurple.copy(alpha = 0.15f),
                modifier = Modifier.size(48.dp),
                strokeWidth = 4.dp
            )
            Spacer(Modifier.height(4.dp))
            Text("${gpuPercent.toInt()}%", style = MaterialTheme.typography.labelLarge, color = NeonPurple)
        }
    }
}

@Composable
fun NetworkCard(latencyMs: Long) {
    val offline = latencyMs <= 0L
    val color = when {
        offline         -> AccentRed
        latencyMs < 30  -> EmeraldGreen
        latencyMs < 80  -> AccentGold
        else            -> AccentRed
    }
    GlassCard(modifier = Modifier.width(140.dp), borderColor = color) {
        Column(modifier = Modifier.padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(Icons.Default.Wifi, null, tint = color, modifier = Modifier.size(36.dp))
            Spacer(Modifier.height(8.dp))
            Text("Network", style = MaterialTheme.typography.labelSmall, color = TextSecondary)
            Text(if (offline) "Offline" else "${latencyMs}ms", style = MaterialTheme.typography.titleMedium, color = color, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
fun SessionDurationCard(durationSeconds: Long) {
    val hours   = durationSeconds / 3600
    val minutes = (durationSeconds % 3600) / 60
    val secs    = durationSeconds % 60
    GlassCard(modifier = Modifier.width(140.dp), borderColor = NeonBlue) {
        Column(modifier = Modifier.padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(Icons.Default.Timer, null, tint = NeonBlue, modifier = Modifier.size(36.dp))
            Spacer(Modifier.height(8.dp))
            Text("Session", style = MaterialTheme.typography.labelSmall, color = TextSecondary)
            Text(
                "%02d:%02d:%02d".format(hours, minutes, secs),
                style = MaterialTheme.typography.titleSmall,
                color = NeonBlue,
                fontWeight = FontWeight.Bold
            )
        }
    }
}

@Composable
fun QueueStatusSection(queues: List<QueueStatus>) {
    GlassCard {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            queues.forEach { queue ->
                QueueRow(queue)
            }
        }
    }
}

@Composable
fun QueueRow(queue: QueueStatus) {
    val color = when (queue.status) {
        PipelineStatus.PROCESSING -> NeonBlue
        PipelineStatus.COMPLETED  -> EmeraldGreen
        PipelineStatus.FAILED     -> AccentRed
        else                      -> TextDisabled
    }
    val animProgress by animateFloatAsState(
        targetValue = (queue.length / 15f).coerceIn(0f, 1f),
        animationSpec = tween(800),
        label = "queue"
    )

    Column {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(color)
                )
                Spacer(Modifier.width(8.dp))
                Text(queue.name, style = MaterialTheme.typography.bodySmall, color = TextSecondary)
            }
            Text(
                "${queue.length} jobs",
                style = MaterialTheme.typography.labelSmall,
                color = color
            )
        }
        Spacer(Modifier.height(4.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(6.dp)
                .clip(RoundedCornerShape(3.dp))
                .background(CardDarker)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(animProgress)
                    .fillMaxHeight()
                    .clip(RoundedCornerShape(3.dp))
                    .background(color)
            )
        }
    }
}

@Composable
fun AdminOverviewCards(admin: AdminDashboard) {
    val metrics = listOf(
        Triple("Total Sessions",   "${admin.totalSessions}",       Icons.Default.VideoLibrary),
        Triple("Today's Sessions", "${admin.todaySessions}",       Icons.Default.Today),
        Triple("Avg Score",        "${admin.avgTeachingScore}%",   Icons.Default.Stars),
        Triple("Upload Success",   "${admin.uploadSuccessRate}%",  Icons.Default.CloudDone),
    )
    LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        items(metrics) { (label, value, icon) ->
            MetricCard(label, value, icon)
        }
    }
}

@Composable
fun MetricCard(label: String, value: String, icon: ImageVector) {
    GlassCard(modifier = Modifier.width(160.dp)) {
        Column(modifier = Modifier.padding(16.dp)) {
            Icon(icon, null, tint = NeonBlue, modifier = Modifier.size(28.dp))
            Spacer(Modifier.height(12.dp))
            Text(value, style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Bold)
            Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun QuickAction(label: String, icon: ImageVector, modifier: Modifier = Modifier, onClick: () -> Unit) {
    GlassCard(modifier = modifier.clip(RoundedCornerShape(16.dp)).clickable { onClick() }) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                Modifier.size(36.dp).clip(RoundedCornerShape(10.dp))
                    .background(MaterialTheme.colorScheme.primaryContainer),
                contentAlignment = Alignment.Center
            ) {
                Icon(icon, null, tint = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.size(20.dp))
            }
            Spacer(Modifier.width(10.dp))
            Text(label, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurface,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
fun WeeklyBarChart(data: List<Float>) {
    // The server sends the last 7 days ending today, so label the bars with those days.
    val days = remember(data.size) {
        val fmt = SimpleDateFormat("EEE", Locale.getDefault())
        val cal = Calendar.getInstance()
        (data.size - 1 downTo 0).map { back ->
            val c = cal.clone() as Calendar
            c.add(Calendar.DAY_OF_YEAR, -back)
            fmt.format(c.time)
        }
    }
    val max  = (data.maxOrNull() ?: 0f).coerceAtLeast(1f)
    if (data.isEmpty() || data.all { it == 0f }) {
        Text("No scored lectures in the last 7 days.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        return
    }

    GlassCard {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceEvenly,
                verticalAlignment = Alignment.Bottom
            ) {
                data.forEachIndexed { i, value ->
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        val animH by animateFloatAsState(
                            targetValue = (value / max),
                            animationSpec = tween(800, delayMillis = i * 80),
                            label = "bar"
                        )
                        Box(
                            modifier = Modifier
                                .width(28.dp)
                                .height((120 * animH).dp)
                                .clip(RoundedCornerShape(topStart = 6.dp, topEnd = 6.dp))
                                .background(MaterialTheme.colorScheme.primary)
                        )
                        Spacer(Modifier.height(4.dp))
                        Text(days.getOrElse(i) { "" }, style = MaterialTheme.typography.labelSmall, color = TextSecondary)
                    }
                }
            }
        }
    }
}

@Composable
fun NotificationsPreview(notifications: List<AppNotification>) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (notifications.isEmpty()) {
            Text(
                "No notifications yet",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        notifications.forEach { notif ->
            NotificationRow(notif)
        }
    }
}

@Composable
fun NotificationRow(notif: AppNotification) {
    val color = when (notif.type) {
        NotificationType.AI_FINISHED    -> EmeraldGreen
        NotificationType.REPORT_READY   -> NeonBlue
        NotificationType.UPLOAD_FAILED  -> AccentRed
        NotificationType.NETWORK_LOST   -> AccentOrange
        else                            -> TextSecondary
    }
    GlassCard(borderColor = if (!notif.isRead) color else GlassBorder) {
        Row(
            modifier = Modifier.padding(12.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                modifier = Modifier
                    .size(8.dp)
                    .clip(CircleShape)
                    .background(if (!notif.isRead) color else Color.Transparent)
            )
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(notif.title, style = MaterialTheme.typography.titleSmall, color = TextPrimary)
                Text(notif.message, style = MaterialTheme.typography.bodySmall, color = TextSecondary)
            }
        }
    }
}

/** Plain section title (no decoration): quiet hierarchy reads better than coloured bars. */
@Composable
fun SectionHeader(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        fontWeight = FontWeight.SemiBold,
        modifier = Modifier.padding(top = 4.dp)
    )
}

@Composable
fun GlassCard(
    modifier: Modifier = Modifier,
    borderColor: Color = Color.Unspecified,
    content: @Composable () -> Unit
) {
    val scheme = MaterialTheme.colorScheme
    val border = if (borderColor == Color.Unspecified) scheme.outlineVariant else borderColor
    // A flat card: surface colour, hairline border, no glow or gradient.
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(16.dp),
        color = CardDark,
        border = BorderStroke(1.dp, if (borderColor == Color.Unspecified) GlassBorder else border)
    ) {
        content()
    }
}
