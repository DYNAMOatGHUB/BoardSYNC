package com.edge.smartboard.ui.reports

import androidx.compose.animation.animateContentSize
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
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.edge.smartboard.models.Report
import com.edge.smartboard.models.SessionEvaluation
import com.edge.smartboard.models.agentPct
import com.edge.smartboard.models.texts
import com.edge.smartboard.theme.*
import com.edge.smartboard.viewmodel.SessionViewModel
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

// ─── Score bands (same limits as the browser monitor) ─────────
private val GoodColor = Color(0xFF0AAC23)
private val FairColor = Color(0xFFE6A100)
private val PoorColor = Color(0xFFDC3C3D)
private val AccentBar: Color get() = if (AppPalette.isDark) Color(0xFF338CED) else Color(0xFF257DE0)
private val Track: Color get() = if (AppPalette.isDark) Color(0xFF1E2A3B) else Color(0xFFE3E8EF)

private data class Band(val label: String, val color: Color, val icon: ImageVector)

private fun band(score: Float): Band = when {
    score >= 80 -> Band("Excellent", GoodColor, Icons.Default.Star)
    score >= 65 -> Band("Good", GoodColor, Icons.Default.CheckCircle)
    score >= 50 -> Band("Fair", FairColor, Icons.Default.Info)
    else        -> Band("Needs improvement", PoorColor, Icons.Default.TrendingDown)
}

/** Whether the report rests on real input. */
private data class Trust(val level: Int, val reasons: List<String>)   // 0 ok, 1 caution, 2 unreliable

private fun trustOf(ev: SessionEvaluation?): Trust {
    if (ev == null) return Trust(0, emptyList())
    val why = mutableListOf<String>()
    var level = 0
    if (ev.transcript.isNullOrBlank()) { why += "No speech was transcribed, so nothing the teacher said was analysed."; level = 2 }
    else if (ev.words < 150) { why += "Only ${ev.words} words were transcribed, which is very little for a lecture."; level = maxOf(level, 1) }
    if (ev.frames <= 1) { why += "Only ${ev.frames} board frame was captured, so board content is missing."; level = maxOf(level, 1) }
    if (ev.evaluation?.audit?.hallucinationRisk.orEmpty().contains("high", ignoreCase = true)) {
        why += "The audit agent rated the risk of made-up findings as high."; level = maxOf(level, 1)
    }
    if (level < 2 && ev.words < 150 && ev.frames <= 1) {
        why.add(0, "Almost nothing real was captured, so this score does not describe the lecture.")
        level = 2
    }
    return Trust(level, why)
}

/** 0-4 rating for the agents' text answers such as "High", "Rare" or "Not used"; null when it can't tell. */
private fun levelOf(text: String): Int? {
    val t = text.lowercase()
    return when {
        t.isBlank() || Regex("not (observed|used|applicable|available|mentioned)|^none|^no\\b|absent|n/a").containsMatchIn(t) -> 0
        Regex("excellent|very high|extensive|frequent|strong").containsMatchIn(t) -> 4
        Regex("high|effective|good|active").containsMatchIn(t) -> 3
        Regex("moderate|medium|some|average|occasional|partial|fair").containsMatchIn(t) -> 2
        Regex("low|rare|minimal|limited|poor|weak|little|few").containsMatchIn(t) -> 1
        else -> null
    }
}

private fun fmtDuration(sec: Int): String = when {
    sec <= 0 -> "–"
    sec < 60 -> "$sec s"
    else -> "${sec / 60} min"
}

@Composable
fun ReportsScreen(
    sessionId: String,
    onLive: (String) -> Unit = {},
    viewModel: SessionViewModel = hiltViewModel()
) {
    val context = LocalContext.current
    val report by viewModel.report.collectAsStateWithLifecycle()
    val evaluation by viewModel.evaluation.collectAsStateWithLifecycle()
    val reportMessage by viewModel.reportMessage.collectAsStateWithLifecycle()

    LaunchedEffect(sessionId) { viewModel.loadReport(sessionId) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(BackgroundDark)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        val r = report
        if (r == null) {
            Text("Teaching report", style = MaterialTheme.typography.headlineSmall, color = TextPrimary, fontWeight = FontWeight.Bold)
            EmptyState(reportMessage, sessionId, onRetry = { viewModel.loadReport(sessionId) }, onLive = onLive)
        } else {
            val ev = evaluation
            val trust = trustOf(ev)
            ReportHeader(r, ev)
            if (trust.level > 0) TrustBanner(trust)
            ScoreHero(r.overallScore, unreliable = trust.level == 2)
            QuickStats(ev)
            SummaryCard(r, ev)
            Breakdown(r, ev)
            FeedbackSection("Strengths", r.strengths, GoodColor, Icons.Default.CheckCircle)
            FeedbackSection("To improve", r.weaknesses, FairColor, Icons.Default.TrendingUp)
            FeedbackSection("Recommendations", r.recommendations, AccentBar, Icons.Default.Lightbulb)
            ev?.evaluation?.let { agents ->
                agents.curriculum?.let { CurriculumCard(it) }
                agents.pedagogy?.let { p ->
                    if (p.strengths.texts().isNotEmpty() || p.weaknesses.texts().isNotEmpty() || !p.summary.isNullOrBlank())
                        TeachingStyleCard(p.strengths.texts(), p.weaknesses.texts(), p.summary)
                }
                RatingCard("Visual teaching", Icons.Default.Image, agents.visualLearning, listOf(
                    "ppt_usage" to "Slides", "diagram_usage" to "Diagrams", "formula_usage" to "Formulas",
                    "code_demonstration" to "Code demos", "visual_effectiveness" to "Effectiveness"))
                RatingCard("Student engagement", Icons.Default.Groups, agents.engagement, listOf(
                    "interaction_level" to "Interaction", "question_frequency" to "Questions",
                    "participation_level" to "Participation", "discussion_quality" to "Discussion"))
                agents.evidence?.let { e ->
                    val pts = e.evidencePoints.texts() + e.supportingObservations.texts()
                    if (pts.isNotEmpty()) CollapsibleList("Evidence from the lecture", Icons.Default.Search, pts, AccentBar, e.summary)
                }
                agents.audit?.let { AuditCard(it.hallucinationRisk, it.inconsistencies.texts() + it.unsupportedClaims.texts(), it.auditSummary) }
            }
            Actions(
                onSharePdf = { shareReportPdf(context, r) },
                onShareText = { shareReportText(context, r) },
                onReanalyse = { viewModel.reprocess(r.sessionId) }
            )
        }
        Spacer(Modifier.height(80.dp))
    }
}

// ─── Building blocks ─────────────────────────────────────────

@Composable
private fun ReportCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(18.dp),
        color = CardDark,
        border = BorderStroke(1.dp, GlassBorder)
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
}

@Composable
private fun CardTitle(text: String, icon: ImageVector? = null, tint: Color = TextSecondary) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) {
            Icon(icon, null, tint = tint, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
        }
        Text(text.uppercase(), style = MaterialTheme.typography.labelMedium, color = TextSecondary,
            fontWeight = FontWeight.SemiBold, letterSpacing = 0.8.sp)
    }
}

@Composable
private fun EmptyState(message: String?, sessionId: String, onRetry: () -> Unit, onLive: (String) -> Unit) {
    ReportCard {
        Box(Modifier.fillMaxWidth().padding(vertical = 30.dp), contentAlignment = Alignment.Center) {
            if (message == null) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    CircularProgressIndicator(color = AccentBar)
                    Spacer(Modifier.height(10.dp))
                    Text("Loading the report…", color = TextSecondary)
                }
            } else {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Default.HourglassTop, null, tint = TextSecondary, modifier = Modifier.size(40.dp))
                    Spacer(Modifier.height(10.dp))
                    Text(message, style = MaterialTheme.typography.bodyMedium, color = TextSecondary, textAlign = TextAlign.Center)
                    Spacer(Modifier.height(14.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = onRetry) { Text("Retry") }
                        if (sessionId.isNotBlank() && sessionId != "all") {
                            Button(onClick = { onLive(sessionId) }) { Text("Watch progress") }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ReportHeader(r: Report, ev: SessionEvaluation?) {
    val subject = ev?.sessionText("subject").orEmpty().ifBlank { "Teaching report" }
    val meta = listOf(ev?.sessionText("teacherName"), ev?.sessionText("topic"), ev?.sessionText("classRoom"))
        .filter { !it.isNullOrBlank() }.joinToString(" · ")
    Column {
        Text(subject, style = MaterialTheme.typography.headlineSmall, color = TextPrimary, fontWeight = FontWeight.Bold,
            maxLines = 2, overflow = TextOverflow.Ellipsis)
        if (meta.isNotEmpty()) Text(meta, style = MaterialTheme.typography.bodyMedium, color = TextSecondary)
        Text(r.sessionId, style = MaterialTheme.typography.labelSmall, color = TextDisabled)
    }
}

@Composable
private fun TrustBanner(trust: Trust) {
    val color = if (trust.level == 2) PoorColor else FairColor
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = color.copy(alpha = 0.10f),
        border = BorderStroke(1.dp, color.copy(alpha = 0.6f)),
        modifier = Modifier.fillMaxWidth()
    ) {
        Row(Modifier.padding(14.dp)) {
            Icon(if (trust.level == 2) Icons.Default.Block else Icons.Default.Warning, null, tint = color, modifier = Modifier.size(22.dp))
            Spacer(Modifier.width(10.dp))
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(if (trust.level == 2) "This report is not reliable" else "Read this report with care",
                    color = TextPrimary, fontWeight = FontWeight.Bold)
                trust.reasons.forEach { Text("• $it", color = TextPrimary, style = MaterialTheme.typography.bodySmall) }
                Text("Fix the recording and tap Re-analyse for a trustworthy score.", color = TextSecondary,
                    style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}

/** 240° gauge: the arc fills to the score in the band colour; ticks mark 50, 65 and 80. */
@Composable
private fun ScoreHero(score: Float, unreliable: Boolean) {
    val b = band(score)
    val color = if (unreliable) TextDisabled else b.color
    val anim by animateFloatAsState(score.coerceIn(0f, 100f) / 100f, tween(1100, easing = FastOutSlowInEasing), label = "gauge")
    val track = Track
    val tickColor = CardDark
    ReportCard {
        CardTitle("Overall score", Icons.Default.Speed)
        Box(Modifier.fillMaxWidth().height(200.dp), contentAlignment = Alignment.Center) {
            Canvas(Modifier.size(200.dp)) {
                val stroke = 18.dp.toPx()
                val inset = stroke / 2 + 4.dp.toPx()
                val arcSize = Size(size.width - 2 * inset, size.height - 2 * inset)
                val topLeft = Offset(inset, inset)
                drawArc(track, 150f, 240f, false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
                if (anim > 0f) drawArc(color, 150f, 240f * anim, false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
                val r = arcSize.width / 2
                val c = Offset(size.width / 2, size.height / 2)
                listOf(50f, 65f, 80f).forEach { t ->
                    val a = Math.toRadians((150 + 240 * t / 100).toDouble())
                    val p0 = Offset(c.x + (r - stroke / 2) * cos(a).toFloat(), c.y + (r - stroke / 2) * sin(a).toFloat())
                    val p1 = Offset(c.x + (r + stroke / 2) * cos(a).toFloat(), c.y + (r + stroke / 2) * sin(a).toFloat())
                    drawLine(tickColor, p0, p1, strokeWidth = 3.dp.toPx())
                }
            }
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("${score.roundToInt()}", fontSize = 54.sp, fontWeight = FontWeight.ExtraBold, color = TextPrimary)
                Text("out of 100", style = MaterialTheme.typography.bodySmall, color = TextSecondary)
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            Surface(shape = RoundedCornerShape(50), color = color.copy(alpha = 0.14f)) {
                Row(Modifier.padding(horizontal = 14.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(if (unreliable) Icons.Default.Block else b.icon, null, tint = color, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(if (unreliable) "Not reliable" else b.label, color = TextPrimary, fontWeight = FontWeight.Bold)
                }
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
            listOf(Triple("0–49", "Needs work", PoorColor), Triple("50–64", "Fair", FairColor),
                Triple("65–79", "Good", GoodColor), Triple("80+", "Excellent", GoodColor)).forEach { (range, label, c) ->
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)).background(c))
                    Spacer(Modifier.height(4.dp))
                    Text(range, style = MaterialTheme.typography.labelSmall, color = TextSecondary)
                    Text(label, fontSize = 10.sp, color = TextDisabled)
                }
            }
        }
    }
}

@Composable
private fun QuickStats(ev: SessionEvaluation?) {
    if (ev == null) return
    val cur = ev.evaluation?.curriculum
    val covered = cur?.coveredTopics.texts().size
    val total = covered + cur?.missingTopics.texts().size
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        StatTile(fmtDuration(ev.durationSeconds), "Length", Icons.Default.Timer, Modifier.weight(1f))
        StatTile("${ev.words}", "Words", Icons.Default.RecordVoiceOver, Modifier.weight(1f))
        StatTile("${ev.frames}", "Board frames", Icons.Default.Dashboard, Modifier.weight(1f))
        StatTile(if (total > 0) "$covered/$total" else "–", "Topics", Icons.Default.MenuBook, Modifier.weight(1f))
    }
}

@Composable
private fun StatTile(value: String, label: String, icon: ImageVector, modifier: Modifier) {
    Surface(modifier, shape = RoundedCornerShape(14.dp), color = CardDark, border = BorderStroke(1.dp, GlassBorder)) {
        Column(Modifier.padding(vertical = 10.dp, horizontal = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, null, tint = AccentBar, modifier = Modifier.size(18.dp))
            Text(value, fontWeight = FontWeight.Bold, fontSize = 17.sp, color = TextPrimary, maxLines = 1)
            Text(label, fontSize = 11.sp, color = TextSecondary, maxLines = 1)
        }
    }
}

@Composable
private fun SummaryCard(r: Report, ev: SessionEvaluation?) {
    val summary = r.executiveSummary ?: ev?.evaluation?.report?.executiveSummary
    val verdict = r.finalVerdict ?: ev?.evaluation?.report?.finalVerdict
    if (summary.isNullOrBlank() && verdict.isNullOrBlank()) return
    ReportCard {
        CardTitle("Summary", Icons.Default.Notes)
        if (!summary.isNullOrBlank()) Text(summary, color = TextPrimary, style = MaterialTheme.typography.bodyLarge, lineHeight = 22.sp)
        if (!verdict.isNullOrBlank()) {
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(AccentBar.copy(alpha = 0.12f))) {
                Box(Modifier.width(4.dp).heightIn(min = 40.dp).background(AccentBar))
                Text(buildString { append("Verdict: "); append(verdict) }, color = TextPrimary,
                    style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(10.dp))
            }
        }
    }
}

@Composable
private fun Breakdown(r: Report, ev: SessionEvaluation?) {
    val ped = ev?.evaluation?.pedagogy
    val metrics = listOf(
        Triple("Topic coverage", "Share of the planned topics taught", r.lessonCoverage),
        Triple("Clarity", "How clearly concepts were explained", r.voiceClarity),
        Triple("Lesson flow", "Logical order and pacing", if (r.lessonFlow > 0f) r.lessonFlow else agentPct(ped?.flowScore)),
        Triple("Examples & visuals", "Use of examples to explain ideas", r.visualTeachingScore),
        Triple("Teacher talk time", "Share of the lecture with speech", r.speakingTime),
        Triple("Student engagement", "Measured participation", r.studentEngagement),
        Triple("Board usage", "How much the board was used", r.boardUsage),
    )
    val measured = metrics.filter { it.third > 0f }
    ReportCard {
        CardTitle("Score breakdown", Icons.Default.BarChart)
        if (measured.isEmpty()) Text("No scores were measured for this lecture.", color = TextSecondary)
        measured.forEach { (name, hint, v) -> MetricBar(name, hint, v) }
        Row(Modifier.fillMaxWidth().padding(top = 2.dp), horizontalArrangement = Arrangement.SpaceBetween) {
            listOf("0", "25", "50", "75", "100").forEach { Text(it, fontSize = 10.sp, color = TextDisabled) }
        }
        val missing = metrics.filter { it.third <= 0f }
        if (missing.isNotEmpty()) Text("Not measured: " + missing.joinToString { it.first },
            style = MaterialTheme.typography.labelSmall, color = TextDisabled)
    }
}

@Composable
private fun MetricBar(name: String, hint: String, value: Float) {
    val anim by animateFloatAsState(value.coerceIn(0f, 100f) / 100f, tween(900, easing = FastOutSlowInEasing), label = name)
    val bar = AccentBar
    val track = Track
    val tick = TextDisabled
    Column {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Bottom) {
            Column(Modifier.weight(1f)) {
                Text(name, color = TextPrimary, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                Text(hint, color = TextSecondary, fontSize = 11.sp)
            }
            Text("${value.roundToInt()}", color = TextPrimary, fontWeight = FontWeight.Bold, fontSize = 18.sp)
        }
        Spacer(Modifier.height(6.dp))
        Canvas(Modifier.fillMaxWidth().height(12.dp)) {
            val rad = CornerRadiusOf(size.height / 2)
            drawRoundRect(track, cornerRadius = rad)
            if (anim > 0f) drawRoundRect(bar, size = Size(size.width * anim, size.height), cornerRadius = rad)
            listOf(0.5f, 0.65f, 0.8f).forEach { t ->
                drawLine(tick.copy(alpha = 0.6f), Offset(size.width * t, -2f), Offset(size.width * t, size.height + 2f), strokeWidth = 1.5f)
            }
        }
    }
}

private fun CornerRadiusOf(r: Float) = androidx.compose.ui.geometry.CornerRadius(r, r)

@Composable
private fun FeedbackSection(title: String, items: List<String>, color: Color, icon: ImageVector) {
    if (items.isEmpty()) return
    CollapsibleList(title, icon, items, color, null, numbered = true)
}

@Composable
private fun CollapsibleList(
    title: String, icon: ImageVector, items: List<String>, color: Color, footer: String?,
    numbered: Boolean = false
) {
    var open by remember { mutableStateOf(true) }
    ReportCard(Modifier.animateContentSize()) {
        Row(Modifier.fillMaxWidth().clickable { open = !open }, verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(26.dp).clip(CircleShape).background(color.copy(alpha = 0.16f)), contentAlignment = Alignment.Center) {
                Icon(icon, null, tint = color, modifier = Modifier.size(16.dp))
            }
            Spacer(Modifier.width(10.dp))
            Text(title, color = TextPrimary, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            Surface(shape = RoundedCornerShape(50), color = color.copy(alpha = 0.14f)) {
                Text("${items.size}", color = TextPrimary, fontSize = 12.sp, fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(horizontal = 9.dp, vertical = 2.dp))
            }
            Icon(if (open) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null, tint = TextSecondary)
        }
        if (open) {
            items.forEachIndexed { i, text ->
                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(CardDarker).padding(10.dp)) {
                    Box(Modifier.size(22.dp).clip(CircleShape).background(color), contentAlignment = Alignment.Center) {
                        if (numbered) Text("${i + 1}", color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                        else Box(Modifier.size(6.dp).clip(CircleShape).background(Color.White))
                    }
                    Spacer(Modifier.width(10.dp))
                    Text(text, color = TextPrimary, style = MaterialTheme.typography.bodyMedium)
                }
            }
            if (!footer.isNullOrBlank()) AgentNote(footer)
        }
    }
}

@Composable
private fun AgentNote(text: String) {
    HorizontalDivider(color = GlassBorder)
    Text(text, color = TextSecondary, style = MaterialTheme.typography.bodySmall)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CurriculumCard(cur: com.edge.smartboard.models.CurriculumOut) {
    val covered = cur.coveredTopics.texts()
    val missing = cur.missingTopics.texts()
    val extra = cur.extraTopics.texts()
    val pct = agentPct(cur.coveragePercentage)
    if (covered.isEmpty() && missing.isEmpty() && pct <= 0f) return
    val anim by animateFloatAsState(pct / 100f, tween(1000), label = "coverage")
    ReportCard {
        CardTitle("Curriculum coverage", Icons.Default.MenuBook)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(contentAlignment = Alignment.Center) {
                CircularProgressIndicator(progress = { anim }, modifier = Modifier.size(76.dp), color = AccentBar,
                    trackColor = Track, strokeWidth = 9.dp, strokeCap = StrokeCap.Round)
                Text("${pct.roundToInt()}%", fontWeight = FontWeight.Bold, color = TextPrimary)
            }
            Spacer(Modifier.width(14.dp))
            Column {
                Text("of the syllabus topics", color = TextPrimary, fontWeight = FontWeight.SemiBold)
                Text("${covered.size} covered · ${missing.size} missing · ${extra.size} extra", color = TextSecondary, fontSize = 13.sp)
            }
        }
        @Composable
        fun group(label: String, list: List<String>, icon: ImageVector, color: Color) {
            if (list.isEmpty()) return
            Text(label, color = TextSecondary, fontSize = 12.sp)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                list.forEach { t ->
                    Surface(shape = RoundedCornerShape(50), color = Color.Transparent, border = BorderStroke(1.dp, color.copy(alpha = 0.55f))) {
                        Row(Modifier.padding(horizontal = 10.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                            Icon(icon, null, tint = color, modifier = Modifier.size(14.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(t, color = TextPrimary, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
        group("Covered", covered, Icons.Default.Check, GoodColor)
        group("Missing", missing, Icons.Default.Close, PoorColor)
        group("Beyond the syllabus", extra, Icons.Default.Add, AccentBar)
        if (!cur.summary.isNullOrBlank()) AgentNote(cur.summary)
    }
}

@Composable
private fun TeachingStyleCard(worked: List<String>, held: List<String>, summary: String?) {
    ReportCard {
        CardTitle("Teaching style", Icons.Default.School)
        if (worked.isNotEmpty()) {
            Text("What worked", color = TextSecondary, fontSize = 12.sp)
            worked.forEach { Bullet(it, Icons.Default.Check, GoodColor) }
        }
        if (held.isNotEmpty()) {
            Text("What held it back", color = TextSecondary, fontSize = 12.sp)
            held.forEach { Bullet(it, Icons.Default.TrendingUp, FairColor) }
        }
        if (!summary.isNullOrBlank()) AgentNote(summary)
    }
}

@Composable
private fun Bullet(text: String, icon: ImageVector, color: Color) {
    Row(verticalAlignment = Alignment.Top) {
        Icon(icon, null, tint = color, modifier = Modifier.size(16.dp).padding(top = 2.dp))
        Spacer(Modifier.width(8.dp))
        Text(text, color = TextPrimary, style = MaterialTheme.typography.bodyMedium)
    }
}

/** Text ratings ("High", "Rare", "Not used") shown as a 4-step meter with the agent's own words. */
@Composable
private fun RatingCard(title: String, icon: ImageVector, data: Map<String, Any?>?, fields: List<Pair<String, String>>) {
    val rows = fields.mapNotNull { (k, label) -> data?.get(k)?.toString()?.takeIf { it.isNotBlank() }?.let { label to it } }
    if (rows.isEmpty()) return
    ReportCard {
        CardTitle(title, icon)
        rows.forEach { (label, text) ->
            val lv = levelOf(text)
            Column {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(label, color = TextPrimary, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                        repeat(4) { i ->
                            Box(Modifier.width(18.dp).height(8.dp).clip(RoundedCornerShape(3.dp))
                                .background(if (lv != null && i < lv) AccentBar else Track))
                        }
                    }
                }
                Text(text, color = TextSecondary, fontSize = 13.sp)
            }
        }
        val summary = data?.get("summary")?.toString()
        if (!summary.isNullOrBlank()) AgentNote(summary)
    }
}

@Composable
private fun AuditCard(risk: String?, issues: List<String>, summary: String?) {
    val r = risk.orEmpty().ifBlank { "unknown" }
    val (color, icon) = when {
        r.contains("high", true) -> PoorColor to Icons.Default.Warning
        r.contains("medium", true) || r.contains("moderate", true) -> FairColor to Icons.Default.Info
        r.contains("low", true) -> GoodColor to Icons.Default.VerifiedUser
        else -> TextDisabled to Icons.Default.HelpOutline
    }
    ReportCard {
        CardTitle("Audit", Icons.Default.Shield)
        Surface(shape = RoundedCornerShape(12.dp), color = color.copy(alpha = 0.14f)) {
            Row(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(icon, null, tint = color, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
                Text("Risk of made-up findings: $r", color = TextPrimary, fontWeight = FontWeight.Bold)
            }
        }
        if (issues.isEmpty()) Text("No inconsistencies or unsupported claims found.", color = TextSecondary, fontSize = 13.sp)
        else issues.forEach { Bullet(it, Icons.Default.ErrorOutline, PoorColor) }
        if (!summary.isNullOrBlank()) AgentNote(summary)
    }
}

@Composable
private fun Actions(onSharePdf: () -> Unit, onShareText: () -> Unit, onReanalyse: () -> Unit) {
    ReportCard {
        CardTitle("Share or redo", Icons.Default.IosShare)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(onClick = onSharePdf, modifier = Modifier.weight(1f).height(48.dp), shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(containerColor = AccentBar, contentColor = Color.White)) {
                Icon(Icons.Default.PictureAsPdf, null, modifier = Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("PDF")
            }
            OutlinedButton(onClick = onShareText, modifier = Modifier.weight(1f).height(48.dp), shape = RoundedCornerShape(12.dp)) {
                Icon(Icons.Default.Share, null, modifier = Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Text")
            }
        }
        OutlinedButton(onClick = onReanalyse, modifier = Modifier.fillMaxWidth().height(48.dp), shape = RoundedCornerShape(12.dp)) {
            Icon(Icons.Default.Refresh, null, modifier = Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text("Re-analyse this lecture")
        }
    }
}

/** Gradient tile button (also used by the session screen). */
@Composable
fun ActionButton(
    text: String,
    icon: ImageVector,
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
