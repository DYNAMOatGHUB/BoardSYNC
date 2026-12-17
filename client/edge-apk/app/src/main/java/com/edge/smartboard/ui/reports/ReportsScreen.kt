package com.edge.smartboard.ui.reports

import androidx.compose.animation.core.*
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.models.Report
import com.edge.smartboard.theme.*
import com.edge.smartboard.ui.dashboard.GlassCard
import com.edge.smartboard.ui.dashboard.SectionHeader
import com.edge.smartboard.viewmodel.SessionViewModel

@Composable
fun ReportsScreen(
    sessionId: String,
    onLive: (String) -> Unit = {},
    viewModel: SessionViewModel = hiltViewModel()
) {
    val context = LocalContext.current
    val report by viewModel.report.collectAsStateWithLifecycle()
    val reportMessage by viewModel.reportMessage.collectAsStateWithLifecycle()

    LaunchedEffect(sessionId) {
        viewModel.loadReport(sessionId)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(BackgroundDark)
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        Text(
            "Teaching Report",
            style = MaterialTheme.typography.headlineMedium,
            color = TextPrimary,
            fontWeight = FontWeight.Bold
        )

        report?.let { r ->
            Text("Lecture ${r.sessionId}", style = MaterialTheme.typography.bodySmall, color = TextSecondary)

            // Overall score hero card
            OverallScoreCard(r.overallScore)

            // Score breakdown
            SectionHeader("Score Breakdown")
            ScoreBreakdownCard(r)

            // Strengths
            SectionHeader("Strengths")
            FeedbackList(r.strengths, EmeraldGreen, Icons.Default.ThumbUp)

            // Weaknesses
            SectionHeader("Areas for Improvement")
            FeedbackList(r.weaknesses, AccentOrange, Icons.Default.Warning)

            // Recommendations
            SectionHeader("Recommendations")
            FeedbackList(r.recommendations, NeonBlue, Icons.Default.Lightbulb)

            // Action buttons
            SectionHeader("Actions")
            ReportActions(
                onShareText = { shareReportText(context, r) },
                onSharePdf  = { shareReportPdf(context, r) }
            )
            OutlinedButton(onClick = { viewModel.reprocess(r.sessionId) }, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Default.Refresh, null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("Re-analyse this lecture")
            }
        } ?: run {
            // Used to spin forever when there was no report (e.g. the Reports tab before any session)
            Box(modifier = Modifier.fillMaxWidth().height(200.dp), contentAlignment = Alignment.Center) {
                val message = reportMessage
                if (message == null) {
                    CircularProgressIndicator(color = NeonBlue)
                } else {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(message, style = MaterialTheme.typography.bodyMedium, color = TextSecondary)
                        Spacer(Modifier.height(12.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { viewModel.loadReport(sessionId) }) { Text("Retry") }
                            if (sessionId.isNotBlank() && sessionId != "all") {
                                OutlinedButton(onClick = { onLive(sessionId) }) { Text("Watch progress") }
                            }
                        }
                    }
                }
            }
        }

        Spacer(Modifier.height(80.dp))
    }
}

@Composable
fun OverallScoreCard(score: Float) {
    GlassCard(
        modifier = Modifier.fillMaxWidth(),
        borderColor = NeonBlue
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .background(
                    Brush.linearGradient(listOf(NeonBlue.copy(alpha = 0.1f), NeonPurple.copy(alpha = 0.1f)))
                )
                .padding(24.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column {
                    Text("Overall Teaching Score", style = MaterialTheme.typography.titleMedium, color = TextSecondary)
                    Text(
                        "%.1f".format(score),
                        style = MaterialTheme.typography.displayMedium,
                        color = NeonBlue,
                        fontWeight = FontWeight.Bold
                    )
                    val grade = when {
                        score >= 90 -> "Excellent"
                        score >= 80 -> "Very Good"
                        score >= 70 -> "Good"
                        score >= 60 -> "Satisfactory"
                        else        -> "Needs Improvement"
                    }
                    Text(grade, style = MaterialTheme.typography.titleSmall, color = EmeraldGreen)
                }

                Box(contentAlignment = Alignment.Center) {
                    val animScore by animateFloatAsState(score / 100f, tween(1000), label = "score")
                    CircularProgressIndicator(
                        progress = { animScore },
                        modifier = Modifier.size(100.dp),
                        color = NeonBlue,
                        trackColor = NeonBlue.copy(alpha = 0.1f),
                        strokeWidth = 8.dp
                    )
                    Text(
                        "${score.toInt()}%",
                        style = MaterialTheme.typography.titleLarge,
                        color = NeonBlue,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        }
    }
}

@Composable
fun ScoreBreakdownCard(report: Report) {
    GlassCard {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val metrics = listOf(
                Triple("Lesson Coverage",     report.lessonCoverage,      NeonBlue),
                Triple("Student Engagement",  report.studentEngagement,   NeonPurple),
                Triple("Speaking Time",       report.speakingTime,        EmeraldGreen),
                Triple("Board Usage",         report.boardUsage,          AccentGold),
                Triple("Visual Teaching",     report.visualTeachingScore, NeonBlue),
                Triple("Voice Clarity",       report.voiceClarity,        EmeraldGreen),
                Triple("Curriculum Align.",   report.curriculumAlignment, NeonPurple),
            )
            // 0 means the pipeline doesn't measure it (yet) for this lecture: hide it instead of
            // showing a misleading 0%.
            val measured = metrics.filter { it.second > 0f }
            measured.forEach { (label, value, color) ->
                ScoreBar(label, value, color)
            }
            if (measured.size < metrics.size) {
                Text(
                    "Not measured for this lecture: " + metrics.filter { it.second <= 0f }.joinToString { it.first },
                    style = MaterialTheme.typography.labelSmall, color = TextSecondary
                )
            }
        }
    }
}

@Composable
fun ScoreBar(label: String, value: Float, color: Color) {
    val animValue by animateFloatAsState(value / 100f, tween(800), label = "bar")
    Column {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(label, style = MaterialTheme.typography.bodySmall, color = TextSecondary)
            Text("%.1f%%".format(value), style = MaterialTheme.typography.labelLarge, color = color)
        }
        Spacer(Modifier.height(4.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(8.dp)
                .clip(RoundedCornerShape(4.dp))
                .background(CardDarker)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(animValue)
                    .fillMaxHeight()
                    .clip(RoundedCornerShape(4.dp))
                    .background(Brush.horizontalGradient(listOf(color.copy(0.5f), color)))
            )
        }
    }
}

@Composable
fun FeedbackList(
    items: List<String>,
    color: Color,
    icon: androidx.compose.ui.graphics.vector.ImageVector
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items.forEach { item ->
            GlassCard(borderColor = color.copy(alpha = 0.3f)) {
                Row(
                    modifier = Modifier.padding(12.dp),
                    verticalAlignment = Alignment.Top
                ) {
                    Icon(icon, null, tint = color, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(10.dp))
                    Text(item, style = MaterialTheme.typography.bodyMedium, color = TextPrimary)
                }
            }
        }
    }
}

@Composable
fun ReportActions(onShareText: () -> Unit, onSharePdf: () -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        ActionButton(
            text = "Share as PDF",
            icon = Icons.Default.PictureAsPdf,
            gradient = Brush.linearGradient(listOf(AccentRed, Color(0xFF880E4F))),
            modifier = Modifier.weight(1f),
            onClick = onSharePdf
        )
        ActionButton(
            text = "Share as text",
            icon = Icons.Default.Share,
            gradient = Brush.linearGradient(listOf(NeonBlue, NeonPurple)),
            modifier = Modifier.weight(1f),
            onClick = onShareText
        )
    }
}

@Composable
fun ActionButton(
    text: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    gradient: Brush,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Box(
        modifier = modifier
            .height(52.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(gradient)
            .clickable { onClick() },
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, null, tint = Color.White, modifier = Modifier.size(18.dp))
            Text(text, color = Color.White, style = MaterialTheme.typography.labelSmall)
        }
    }
}

// ─── Sharing ───────────────────────────────────────────────
private fun reportLines(r: Report): List<String> = buildList {
    add("BoardSYNC teaching report — ${r.sessionId}")
    add("Overall score: %.1f / 100".format(r.overallScore))
    add("")
    listOf(
        "Lesson coverage" to r.lessonCoverage, "Speaking time" to r.speakingTime,
        "Examples & visuals" to r.visualTeachingScore, "Clarity" to r.voiceClarity,
        "Curriculum alignment" to r.curriculumAlignment
    ).filter { it.second > 0f }.forEach { (k, v) -> add("$k: %.1f%%".format(v)) }
    fun section(title: String, items: List<String>) {
        if (items.isEmpty()) return
        add("")
        add(title)
        items.forEach { add("• $it") }
    }
    section("Strengths", r.strengths)
    section("Areas for improvement", r.weaknesses)
    section("Recommendations", r.recommendations)
}

private fun shareReportText(context: android.content.Context, r: Report) {
    val send = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(android.content.Intent.EXTRA_SUBJECT, "Teaching report ${r.sessionId}")
        putExtra(android.content.Intent.EXTRA_TEXT, reportLines(r).joinToString("\n"))
    }
    context.startActivity(android.content.Intent.createChooser(send, "Share report"))
}

/** Writes the report to a simple A4 PDF (Android's PdfDocument) and opens the share sheet. */
private fun shareReportPdf(context: android.content.Context, r: Report) {
    try {
        val doc = android.graphics.pdf.PdfDocument()
        val paint = android.graphics.Paint().apply { textSize = 11f; isAntiAlias = true }
        val title = android.graphics.Paint(paint).apply { textSize = 16f; isFakeBoldText = true }
        val pageW = 595; val pageH = 842; val margin = 40f; val lineH = 16f
        var pageNo = 1
        var page = doc.startPage(android.graphics.pdf.PdfDocument.PageInfo.Builder(pageW, pageH, pageNo).create())
        var y = margin + 10f
        reportLines(r).forEachIndexed { i, raw ->
            // wrap long lines to the page width
            val words = raw.split(" ")
            var line = ""
            val wrapped = mutableListOf<String>()
            for (w in words) {
                val candidate = if (line.isEmpty()) w else "$line $w"
                if (paint.measureText(candidate) > pageW - 2 * margin && line.isNotEmpty()) {
                    wrapped.add(line); line = w
                } else line = candidate
            }
            wrapped.add(line)
            for (text in wrapped) {
                if (y > pageH - margin) {
                    doc.finishPage(page)
                    pageNo++
                    page = doc.startPage(android.graphics.pdf.PdfDocument.PageInfo.Builder(pageW, pageH, pageNo).create())
                    y = margin + 10f
                }
                page.canvas.drawText(text, margin, y, if (i == 0) title else paint)
                y += if (i == 0) 24f else lineH
            }
        }
        doc.finishPage(page)
        val dir = java.io.File(context.cacheDir, "reports").apply { mkdirs() }
        val file = java.io.File(dir, "report_${r.sessionId}.pdf")
        java.io.FileOutputStream(file).use { doc.writeTo(it) }
        doc.close()

        val uri = androidx.core.content.FileProvider.getUriForFile(context, context.packageName + ".fileprovider", file)
        val send = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
            type = "application/pdf"
            putExtra(android.content.Intent.EXTRA_STREAM, uri)
            addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(android.content.Intent.createChooser(send, "Share report PDF"))
    } catch (e: Exception) {
        android.widget.Toast.makeText(context, "Could not create the PDF: ${e.message}", android.widget.Toast.LENGTH_LONG).show()
    }
}
