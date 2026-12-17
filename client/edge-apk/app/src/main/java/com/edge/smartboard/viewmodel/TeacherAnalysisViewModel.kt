package com.edge.smartboard.viewmodel

import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject
import com.edge.smartboard.models.CreateUserRequest
import com.edge.smartboard.models.Report
import com.edge.smartboard.models.TeacherSummary

// ─── Data models ──────────────────────────────────────────
data class TeacherProfile(
    val id: String,
    val email: String = "",
    val name: String,
    val subject: String,
    val department: String,
    val uploadCount: Int = 0,
    val avgScore: Float = 0f,
    val lastUploadDate: Long? = null,
    val analysisLevel: AnalysisLevel = AnalysisLevel.BASIC
)

enum class AnalysisLevel(val label: String, val minUploads: Int, val color: Long) {
    BASIC("Basic Analysis", 0, 0xFF64B5F6),       // blue  — 1st upload
    INTERMEDIATE("Intermediate", 3, 0xFF81C784),   // green — 3+ uploads
    ADVANCED("Advanced AI", 7, 0xFFBA68C8),        // purple — 7+ uploads
    EXPERT("Expert Insights", 15, 0xFFFFD54F)      // gold — 15+ uploads
}

data class RecordingEntry(
    val id: String,
    val teacherId: String,
    val filename: String,
    val durationSeconds: Long,
    val fileSizeBytes: Long,
    val uploadedAt: Long,
    val score: Float,
    val analysisLevel: AnalysisLevel,
    val engagementScore: Float,
    val clarityScore: Float,
    val boardUsageScore: Float,
    val transcript: String,
    /** COMPLETED, PROCESSING, FAILED... as the server reports it. */
    val status: String = "COMPLETED"
)

data class TeacherAnalysisUiState(
    val teachers: List<TeacherProfile> = emptyList(),
    val selectedTeacher: TeacherProfile? = null,
    val recordings: List<RecordingEntry> = emptyList(),
    val isUploading: Boolean = false,
    val uploadProgress: Int = 0,
    val uploadSpeedKBps: Float = 0f,
    val uploadError: String? = null,
    val isAnalyzing: Boolean = false,
    val analysisProgress: Int = 0,
    val analysisStage: String = "",
    val latestReport: TeacherDetailReport? = null,
    val showAddTeacher: Boolean = false,
    val isLoading: Boolean = false,
    val loadError: String? = null,
    val isAdmin: Boolean = false,
    val addTeacherError: String? = null
)

data class TeacherDetailReport(
    val teacherId: String,
    val totalRecordings: Int,
    val avgOverallScore: Float,
    val avgEngagement: Float,
    val avgClarity: Float,
    val avgBoardUsage: Float,
    val trend: String,          // "IMPROVING", "STABLE", "DECLINING"
    val strengths: List<String>,
    val growthAreas: List<String>,
    val recommendations: List<String>,
    val analysisLevel: AnalysisLevel
)

// ─── ViewModel ────────────────────────────────────────────
@HiltViewModel
class TeacherAnalysisViewModel @Inject constructor(
    private val repository: com.edge.smartboard.repository.EdgeRepository,
    private val videoProcessor: com.edge.smartboard.processing.VideoProcessor
) : ViewModel() {

    private val _uiState = MutableStateFlow(TeacherAnalysisUiState())
    val uiState: StateFlow<TeacherAnalysisUiState> = _uiState.asStateFlow()

    /** Server reports by session id, used for the per-teacher averages and recommendations. */
    private var reportsById: Map<String, Report> = emptyMap()
    private var summaries: List<TeacherSummary> = emptyList()

    init {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(isAdmin = repository.getCurrentUser()?.role == "admin")
        }
        refresh()
    }

    /** Loads teachers (accounts + everyone who has recordings) and their reports from the server. */
    fun refresh() {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(isLoading = true)
            val teachersResult = repository.getTeachers()
            repository.getReports().getOrNull()?.let { list -> reportsById = list.associateBy { it.sessionId } }
            teachersResult.onSuccess { summaries = it }

            val teachers = summaries.map { it.toProfile() }
            val selectedId = _uiState.value.selectedTeacher?.id
            _uiState.value = _uiState.value.copy(
                teachers  = teachers,
                isLoading = false,
                loadError = teachersResult.exceptionOrNull()?.message
            )
            teachers.firstOrNull { it.id == selectedId }?.let { selectTeacher(it) }
        }
    }

    private fun TeacherSummary.toProfile() = TeacherProfile(
        id             = id,
        email          = email.orEmpty(),
        name           = name,
        subject        = subject.orEmpty().ifBlank { "—" },
        department     = department.orEmpty().ifBlank { "—" },
        uploadCount    = sessionCount,
        avgScore       = avgScore ?: 0f,
        lastUploadDate = recordings.firstOrNull()?.date,
        analysisLevel  = analysisLevelFor(sessionCount)
    )

    // ── Select teacher ─────────────────────────────────────
    fun selectTeacher(teacher: TeacherProfile) {
        val summary = summaries.firstOrNull { it.id == teacher.id }
        val count = summary?.recordings?.size ?: 0
        val recordings = summary?.recordings.orEmpty().mapIndexed { i, r ->
            val rep = reportsById[r.sessionId]
            val title = listOfNotNull(r.subject?.takeIf { it.isNotBlank() }, r.topic?.takeIf { it.isNotBlank() })
                .joinToString(" · ").ifBlank { r.sessionId }
            RecordingEntry(
                id              = r.sessionId,
                teacherId       = teacher.id,
                filename        = title,
                durationSeconds = r.durationSeconds,
                fileSizeBytes   = 0L,
                uploadedAt      = r.date,
                score           = r.score ?: 0f,
                analysisLevel   = analysisLevelFor(count - i),
                engagementScore = rep?.lessonCoverage ?: 0f,
                clarityScore    = rep?.voiceClarity ?: 0f,
                boardUsageScore = rep?.visualTeachingScore ?: 0f,
                transcript      = r.sessionId,
                status          = r.status
            )
        }
        _uiState.value = _uiState.value.copy(
            selectedTeacher = teacher,
            recordings = recordings,
            latestReport = generateReport(teacher, recordings),
            isUploading = false,
            uploadProgress = 0
        )
    }

    fun clearSelection() {
        _uiState.value = _uiState.value.copy(
            selectedTeacher = null,
            recordings = emptyList(),
            latestReport = null
        )
    }

    // ── Upload a new recording (real pipeline) ─────────────
    fun uploadRecording(teacher: TeacherProfile, videoFile: java.io.File) {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(
                isUploading = true, uploadProgress = 0, uploadError = null,
                isAnalyzing = false
            )

            try {
                // Step 1 — Extract frames + audio
                val processed = videoProcessor.process(videoFile) { stage, pct ->
                    _uiState.value = _uiState.value.copy(
                        isUploading     = true,
                        uploadProgress  = (pct * 0.6).toInt(),   // frames = first 60%
                        analysisStage   = stage
                    )
                }

                // Step 2 — Upload to server
                _uiState.value = _uiState.value.copy(
                    uploadProgress = 60,
                    analysisStage  = "Uploading to server…"
                )

                val result = repository.uploadTeacherSession(
                    videoFile     = processed.videoFile,
                    frames        = processed.frames,
                    audioFile     = processed.audioFile,
                    teacherId     = teacher.id,
                    teacherName   = teacher.name,
                    subject       = teacher.subject.takeIf { it != "—" } ?: "General",
                    durationMs    = processed.durationMs,
                    fileSizeBytes = processed.fileSizeBytes
                )

                // A failed upload used to be shown as a scored recording anyway.
                if (result.isFailure) {
                    throw Exception(result.exceptionOrNull()?.message ?: "server rejected the upload")
                }
                val sessionId = result.getOrNull()?.sessionId ?: "R-${System.currentTimeMillis()}"

                // The real score is produced on the server a few minutes later (Reports tab),
                // so no made-up score or fake progress animation is shown here.
                _uiState.value = _uiState.value.copy(uploadProgress = 100, analysisStage = "Uploaded")

                _uiState.value = _uiState.value.copy(
                    isAnalyzing     = false,
                    isUploading     = false,
                    analysisProgress = 0,
                    analysisStage   = "",
                    uploadError     = null
                )
                Log.d("TeacherAnalysis", "Uploaded as $sessionId")
                refresh()   // the new recording shows as PROCESSING until the server has scored it

                // Clean up temp files
                processed.frames.forEach { it.delete() }
                processed.audioFile?.delete()

            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isUploading  = false,
                    isAnalyzing  = false,
                    uploadError  = "Upload failed: ${e.message}"
                )
            }
        }
    }

    // ── Add new teacher (creates a teacher login on the server; admins only) ──
    fun addTeacher(name: String, email: String, password: String, subject: String, department: String) {
        viewModelScope.launch {
            val result = repository.createUser(
                CreateUserRequest(name = name, email = email, password = password,
                    role = "teacher", department = department, subject = subject)
            )
            if (result.isSuccess) {
                _uiState.value = _uiState.value.copy(showAddTeacher = false, addTeacherError = null)
                refresh()
            } else {
                _uiState.value = _uiState.value.copy(addTeacherError = result.exceptionOrNull()?.message)
            }
        }
    }

    fun setShowAddTeacher(show: Boolean) {
        _uiState.value = _uiState.value.copy(showAddTeacher = show, addTeacherError = null)
    }

    // ── Helpers ────────────────────────────────────────────
    private fun analysisLevelFor(count: Int): AnalysisLevel = when {
        count >= AnalysisLevel.EXPERT.minUploads       -> AnalysisLevel.EXPERT
        count >= AnalysisLevel.ADVANCED.minUploads     -> AnalysisLevel.ADVANCED
        count >= AnalysisLevel.INTERMEDIATE.minUploads -> AnalysisLevel.INTERMEDIATE
        else                                           -> AnalysisLevel.BASIC
    }

    private fun generateReport(teacher: TeacherProfile, recordings: List<RecordingEntry>): TeacherDetailReport {
        if (recordings.isEmpty()) {
            return TeacherDetailReport(
                teacherId       = teacher.id,
                totalRecordings = 0,
                avgOverallScore = 0f,
                avgEngagement   = 0f,
                avgClarity      = 0f,
                avgBoardUsage   = 0f,
                trend           = "N/A",
                strengths       = emptyList(),
                growthAreas     = listOf("Upload your first recording to begin analysis"),
                recommendations = listOf("Start by recording a 30-min class session"),
                analysisLevel   = AnalysisLevel.BASIC
            )
        }

        val scored = recordings.filter { it.status == "COMPLETED" }
        if (scored.isEmpty()) {
            return TeacherDetailReport(
                teacherId       = teacher.id,
                totalRecordings = 0,
                avgOverallScore = 0f, avgEngagement = 0f, avgClarity = 0f, avgBoardUsage = 0f,
                trend           = "N/A",
                strengths       = emptyList(),
                growthAreas     = emptyList(),
                recommendations = emptyList(),
                analysisLevel   = teacher.analysisLevel
            )
        }
        val avgScore      = scored.map { it.score }.average().toFloat()
        val avgEngagement = scored.map { it.engagementScore }.average().toFloat()
        val avgClarity    = scored.map { it.clarityScore }.average().toFloat()
        val avgBoard      = scored.map { it.boardUsageScore }.average().toFloat()

        val trend = if (scored.size >= 2) {
            val latest = scored.take(3).map { it.score }.average()
            val earlier = scored.drop(scored.size / 2).map { it.score }.average()
            when {
                latest > earlier + 2f -> "IMPROVING"
                latest < earlier - 2f -> "DECLINING"
                else                  -> "STABLE"
            }
        } else "STABLE"

        // Strengths, growth areas and recommendations come from the AI report of the newest
        // analysed recordings (they used to be fixed text).
        val reports = scored.mapNotNull { reportsById[it.id] }
        val recommendations = reports.flatMap { it.recommendations }.distinct().take(5)
            .ifEmpty { reports.flatMap { it.weaknesses }.distinct().take(3) }

        return TeacherDetailReport(
            teacherId       = teacher.id,
            totalRecordings = scored.size,
            avgOverallScore = avgScore,
            avgEngagement   = avgEngagement,
            avgClarity      = avgClarity,
            avgBoardUsage   = avgBoard,
            trend           = trend,
            strengths       = reports.flatMap { it.strengths }.distinct().take(5),
            growthAreas     = reports.flatMap { it.weaknesses }.distinct().take(5),
            recommendations = recommendations,
            analysisLevel   = teacher.analysisLevel
        )
    }
}
