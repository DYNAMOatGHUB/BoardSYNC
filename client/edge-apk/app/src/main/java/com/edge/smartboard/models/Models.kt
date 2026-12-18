package com.edge.smartboard.models

import androidx.room.Entity
import androidx.room.PrimaryKey
import com.google.gson.annotations.SerializedName

// ─── Auth ────────────────────────────────────────────────
data class LoginRequest(
    val email: String,
    val password: String,
    /** Tells the server this is the board app: only staff accounts may sign in here (admins and HODs use the website). */
    val client: String = "app"
)

data class LoginResponse(
    val access_token: String,
    val token_type: String,
    val user: UserInfo
)

data class UserInfo(
    val id: String,
    val name: String,
    val email: String,
    val school: String,
    val role: String,
    val avatar: String? = null,
    val department: String? = null,
    val subject: String? = null,
    /** True while the account still has the password an admin gave it. */
    val mustChangePassword: Boolean = false
)

val UserInfo.isAdmin: Boolean get() = role == "admin"

// ─── Accounts (admin) ────────────────────────────────────
data class CreateUserRequest(
    val name: String,
    val email: String,
    val password: String,
    val role: String = "teacher",
    val department: String = "",
    val subject: String = ""
)

data class ChangePasswordRequest(
    val old_password: String,
    val new_password: String
)

data class SimpleResponse(
    val success: Boolean = false,
    val message: String? = null
)

// ─── Lists the admin manages (GET /api/v1/catalog) ───────
data class CatalogTopic(val id: String = "", val name: String = "")

data class CatalogSubject(
    val id: String = "",
    val name: String = "",
    val code: String? = null,
    val department: String? = null,
    val year: Int = 0,
    val yearLabel: String? = null,
    val topics: List<CatalogTopic> = emptyList(),
    /** True when the admin stored reference material (book, slides...) the lecture will be compared with. */
    val hasReference: Boolean = false
)

data class AppCatalog(
    val subjects: List<CatalogSubject> = emptyList(),
    val classrooms: List<String> = emptyList()
)

/** What the teacher enters before a recording; sent with the upload so the report is filed correctly. */
data class LectureInfo(
    val teacherName: String = "",
    val subject: String = "",
    val topic: String = "",
    val classRoom: String = "",
    val department: String = ""
)

// ─── Teachers (built by the server from accounts + sessions) ──
data class TeacherRecording(
    val sessionId: String = "",
    val date: Long = 0L,
    val subject: String? = null,
    val topic: String? = null,
    val status: String = "",
    val score: Float? = null,
    val durationSeconds: Long = 0L,
    val imageCount: Int = 0,
    val hasAudio: Boolean = true
)

data class TeacherSummary(
    val id: String = "",
    val name: String = "",
    val email: String? = null,
    val department: String? = null,
    val subject: String? = null,
    val recordings: List<TeacherRecording> = emptyList(),
    val sessionCount: Int = 0,
    val avgScore: Float? = null,
    val latestScore: Float? = null,
    val trend: Float = 0f
)

// ─── Session ─────────────────────────────────────────────
@Entity(tableName = "sessions")
data class Session(
    @PrimaryKey val sessionId: String,
    val teacherName: String,
    val subject: String,
    val classRoom: String,
    val department: String,
    val date: Long,
    val durationSeconds: Long = 0L,
    val imageCount: Int = 0,
    val audioFile: String? = null,
    val storageBytes: Long = 0L,
    val status: SessionStatus = SessionStatus.RECORDING,
    val score: Float? = null
)

enum class SessionStatus { RECORDING, COMPLETED, UPLOADING, PROCESSING, FAILED, UPLOADED }

// ─── Screen Recording ────────────────────────────────────
data class RecordingState(
    val isRecording: Boolean     = false,
    val isPaused: Boolean        = false,
    val durationSeconds: Long    = 0L,
    val fileSizeBytes: Long      = 0L,
    val savedFilePath: String?   = null
)

// ─── Capture (legacy, kept for backward compat) ──────────
data class CaptureState(
    val isCapturing: Boolean     = false,
    val isPaused: Boolean        = false,
    val currentFps: Int          = 1,
    val frameCount: Int          = 0,
    val uniqueFrames: Int        = 0,
    val duplicatesRemoved: Int   = 0,
    val compressionRatio: Float  = 0f,
    val quality: CaptureQuality  = CaptureQuality.MEDIUM
)

enum class CaptureQuality { LOW, MEDIUM, HIGH }

// ─── Audio ───────────────────────────────────────────────
data class AudioState(
    val isRecording: Boolean = false,
    val isPaused: Boolean = false,
    val durationMs: Long = 0L,
    val audioLevels: List<Float> = emptyList(),
    val savedFilePath: String? = null
)

// ─── Upload ──────────────────────────────────────────────
data class UploadState(
    val isUploading: Boolean = false,
    val progressPercent: Int = 0,
    val speedKBps: Float = 0f,
    val remainingSeconds: Long = 0L,
    val sessionId: String? = null
)

// ─── AI Status ───────────────────────────────────────────
data class QueueStatus(
    val name: String,
    val length: Int,
    val status: PipelineStatus,
    val latencyMs: Long = 0L
)

enum class PipelineStatus { IDLE, PROCESSING, COMPLETED, FAILED }

data class SystemMetrics(
    val cpuPercent: Float = 0f,
    val gpuMemoryMb: Int = 0,
    val gpuPercent: Float = 0f,
    val queues: List<QueueStatus> = emptyList()
)

// ─── Report ──────────────────────────────────────────────
data class Report(
    val sessionId: String,
    val overallScore: Float,
    val lessonCoverage: Float,
    val studentEngagement: Float,
    val speakingTime: Float,
    val boardUsage: Float,
    val visualTeachingScore: Float,
    val voiceClarity: Float,
    val curriculumAlignment: Float,
    val strengths: List<String>,
    val weaknesses: List<String>,
    val recommendations: List<String>,
    val lessonFlow: Float = 0f,
    val executiveSummary: String? = null,
    val finalVerdict: String? = null
)

// ─── Full AI evaluation (GET /session/{id}/evaluation) ──────
// The agents are LLMs, so every field is optional and loosely typed: lists may hold non-strings and
// numbers may arrive as text. Use the helpers below instead of reading the raw fields.
data class SessionEvaluation(
    val session: Map<String, Any?>? = null,
    val summary: Report? = null,
    val evaluation: AgentOutputs? = null,
    val transcript: String? = null,
    val words: Int = 0,
    val utterances: Int = 0,
    val frames: Int = 0,
    val board: String? = null
) {
    fun sessionText(key: String): String = session?.get(key)?.toString().orEmpty()
    val durationSeconds: Int get() = (session?.get("durationSeconds") as? Number)?.toInt() ?: 0
    val status: String get() = sessionText("status")
}

data class AgentOutputs(
    val report: FinalReportOut? = null,
    val curriculum: CurriculumOut? = null,
    val pedagogy: PedagogyOut? = null,
    @SerializedName("visual_learning") val visualLearning: Map<String, Any?>? = null,
    val engagement: Map<String, Any?>? = null,
    val evidence: EvidenceOut? = null,
    val audit: AuditOut? = null
)

data class FinalReportOut(
    @SerializedName("executive_summary") val executiveSummary: String? = null,
    @SerializedName("final_verdict") val finalVerdict: String? = null
)

data class CurriculumOut(
    @SerializedName("coverage_percentage") val coveragePercentage: Any? = null,
    @SerializedName("covered_topics") val coveredTopics: List<Any?>? = null,
    @SerializedName("missing_topics") val missingTopics: List<Any?>? = null,
    @SerializedName("extra_topics") val extraTopics: List<Any?>? = null,
    val summary: String? = null
)

data class PedagogyOut(
    @SerializedName("clarity_score") val clarityScore: Any? = null,
    @SerializedName("flow_score") val flowScore: Any? = null,
    @SerializedName("example_score") val exampleScore: Any? = null,
    val strengths: List<Any?>? = null,
    val weaknesses: List<Any?>? = null,
    val summary: String? = null
)

data class EvidenceOut(
    @SerializedName("evidence_points") val evidencePoints: List<Any?>? = null,
    @SerializedName("supporting_observations") val supportingObservations: List<Any?>? = null,
    val summary: String? = null
)

data class AuditOut(
    val inconsistencies: List<Any?>? = null,
    @SerializedName("unsupported_claims") val unsupportedClaims: List<Any?>? = null,
    @SerializedName("hallucination_risk") val hallucinationRisk: String? = null,
    @SerializedName("audit_summary") val auditSummary: String? = null
)

/** Non-blank strings of an LLM list field. */
fun List<Any?>?.texts(): List<String> = this.orEmpty().mapNotNull { it?.toString()?.trim() }.filter { it.isNotEmpty() }

/** An agent score (0-10 or 0-100, number or text) as 0-100. */
fun agentPct(v: Any?): Float {
    val f = when (v) { is Number -> v.toFloat(); is String -> v.trim().removeSuffix("%").toFloatOrNull(); else -> null } ?: return 0f
    return (if (f <= 10f) f * 10f else f).coerceIn(0f, 100f)
}

// ─── Live Processing ─────────────────────────────────────
data class LiveFrame(
    val frameIndex: Int,
    val transcript: String,
    val speakerLabel: String,
    val detectedText: String,
    val visualContext: String,
    val diagramDetected: Boolean,
    val mathDetected: Boolean,
    val chartDetected: Boolean,
    val whiteboardDetected: Boolean,
    val currentAgent: AgentType
)

enum class AgentType {
    RETRIEVER, CONTENT_GRADER, PEDAGOGY, AUDITOR, REPORT_WRITER
}

// ─── Dashboard ───────────────────────────────────────────
data class DashboardState(
    val screenCaptureActive: Boolean = false,
    val audioRecordingActive: Boolean = false,
    val aiProcessingActive: Boolean = false,
    val uploadQueueSize: Int = 0,
    val gpuStatus: Float = 0f,
    val networkHealthMs: Long = 0L,
    val sessionDurationSeconds: Long = 0L,
    val deviceName: String = "Edge Smartboard",
    val schoolName: String = "Loading...",
    val notifications: Int = 0
)

// ─── Notification ────────────────────────────────────────
data class AppNotification(
    val id: String,
    val type: NotificationType,
    val title: String,
    val message: String,
    val timestamp: Long,
    val isRead: Boolean = false,
    val sessionId: String? = null
)

enum class NotificationType {
    LOW_CONFIDENCE, UPLOAD_FAILED, QUEUE_FULL, AI_FINISHED, REPORT_READY, NETWORK_LOST,
    UPLOAD_RECEIVED, AI_FAILED
}

// ─── Admin Dashboard ─────────────────────────────────────
data class AdminDashboard(
    val totalSessions: Int = 0,
    val todaySessions: Int = 0,
    val avgTeachingScore: Float = 0f,
    val gpuUtilization: Float = 0f,
    val cpuUtilization: Float = 0f,
    val storageUsedGb: Float = 0f,
    val uploadSuccessRate: Float = 0f,
    val weeklyData: List<Float> = emptyList(),
    val monthlyData: List<Float> = emptyList(),
    val monthlyLabels: List<String> = emptyList(),
    val departmentData: Map<String, Float> = emptyMap()
)

// ─── History item ────────────────────────────────────────
data class HistoryItem(
    val session: Session,
    val report: Report? = null
)

// ─── API responses ───────────────────────────────────────
data class UploadResponse(
    val success: Boolean,
    val sessionId: String,
    val message: String
)

data class ApiError(
    val detail: String
)

// ─── Teacher upload ───────────────────────────────────────
data class TeacherUploadResponse(
    val success: Boolean,
    val sessionId: String,
    val teacherId: String,
    val framesReceived: Int,
    val audioReceived: Boolean,
    val message: String
)

// ─── Local Recording (Room entity) ───────────────────────
@Entity(tableName = "local_recordings")
data class LocalRecording(
    @PrimaryKey(autoGenerate = true)
    val id: Long = 0,

    // File paths
    val videoPath: String,
    val framesDir: String?,          // dir containing extracted JPEGs
    val audioPath: String?,          // extracted WAV file

    // Metadata
    val filename: String,
    val durationSeconds: Long,
    val fileSizeBytes: Long,
    val frameCount: Int,
    val recordedAt: Long = System.currentTimeMillis(),

    // Upload / processing
    val uploadStatus: String = "PENDING",  // PENDING | PROCESSING | UPLOADED | FAILED
    val serverSessionId: String? = null,
    val analysisScore: Float? = null,
    val errorMessage: String? = null
)
