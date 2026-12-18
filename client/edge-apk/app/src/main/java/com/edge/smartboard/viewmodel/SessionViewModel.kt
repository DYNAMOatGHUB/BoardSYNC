package com.edge.smartboard.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.edge.smartboard.models.*
import com.edge.smartboard.repository.EdgeRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject
import kotlin.random.Random
import android.content.Context
import dagger.hilt.android.qualifiers.ApplicationContext
import com.edge.smartboard.worker.UploadWorker

@HiltViewModel
class SessionViewModel @Inject constructor(
    private val repository: EdgeRepository,
    @ApplicationContext private val context: Context
) : ViewModel() {

    val sessions = repository.getAllSessions()

    /** Every recording the server has (History screen), newest first. */
    private val _serverSessions = MutableStateFlow<List<Session>>(emptyList())
    val serverSessions: StateFlow<List<Session>> = _serverSessions.asStateFlow()

    private val _sessionsLoading = MutableStateFlow(false)
    val sessionsLoading: StateFlow<Boolean> = _sessionsLoading.asStateFlow()

    private val _sessionsError = MutableStateFlow<String?>(null)
    val sessionsError: StateFlow<String?> = _sessionsError.asStateFlow()

    fun refreshServerSessions() {
        viewModelScope.launch {
            _sessionsLoading.value = true
            val result = repository.getServerSessions()
            result.onSuccess { _serverSessions.value = it }
            _sessionsError.value = result.exceptionOrNull()?.message
            _sessionsLoading.value = false
        }
    }

    private val _uploadState = MutableStateFlow(UploadState())
    val uploadState: StateFlow<UploadState> = _uploadState.asStateFlow()

    private val _selectedSession = MutableStateFlow<Session?>(null)
    val selectedSession: StateFlow<Session?> = _selectedSession.asStateFlow()

    private val _report = MutableStateFlow<Report?>(null)
    val report: StateFlow<Report?> = _report.asStateFlow()

    /** Full agent output for the report on screen (null while loading, or if the server is older). */
    private val _evaluation = MutableStateFlow<SessionEvaluation?>(null)
    val evaluation: StateFlow<SessionEvaluation?> = _evaluation.asStateFlow()

    /** Why there is no report (no reports yet, not ready, offline). null while loading or when a report is shown. */
    private val _reportMessage = MutableStateFlow<String?>(null)
    val reportMessage: StateFlow<String?> = _reportMessage.asStateFlow()

    private val _liveFrame = MutableStateFlow<LiveFrame?>(null)
    val liveFrame: StateFlow<LiveFrame?> = _liveFrame.asStateFlow()

    fun createSession(
        teacherName: String,
        subject: String,
        classRoom: String,
        department: String
    ): Session {
        val session = Session(
            sessionId    = "SID-${System.currentTimeMillis()}",
            teacherName  = teacherName,
            subject      = subject,
            classRoom    = classRoom,
            department   = department,
            date         = System.currentTimeMillis(),
            status       = SessionStatus.RECORDING
        )
        viewModelScope.launch { repository.saveSession(session) }
        return session
    }

    fun selectSession(session: Session) {
        _selectedSession.value = session
    }

    fun startUpload(session: Session) {
        _uploadState.value = UploadState(isUploading = true, sessionId = session.sessionId)
        
        // ScreenCaptureService writes its zip to getExternalFilesDir(null); older builds used cacheDir.
        val candidates = listOfNotNull(
            context.getExternalFilesDir(null)?.let { java.io.File(it, "${session.sessionId}.zip") },
            java.io.File(context.cacheDir, "${session.sessionId}.zip")
        )
        val zip = candidates.firstOrNull { it.exists() }

        viewModelScope.launch {
            if (zip == null) {
                // Nothing to send: don't pretend the upload happened.
                repository.updateSession(session.copy(status = SessionStatus.FAILED))
                _uploadState.value = UploadState(isUploading = false, progressPercent = 0)
                return@launch
            }
            UploadWorker.enqueue(context, session.sessionId, zip.absolutePath)
            // The worker uploads in the background (with retries); the server then runs the pipeline.
            repository.updateSession(session.copy(status = SessionStatus.UPLOADING))
            _uploadState.value = UploadState(isUploading = false, progressPercent = 100)
        }
    }

    fun cancelUpload() {
        _uploadState.value = UploadState()
    }

    fun retryUpload(session: Session) = startUpload(session)

    fun loadReport(sessionId: String) {
        viewModelScope.launch {
            _report.value = null
            _evaluation.value = null
            _reportMessage.value = null   // shows the spinner

            if (sessionId.isBlank() || sessionId == "all") {
                // Reports tab: show the newest report the server has
                val result = repository.getReports()
                val latest = result.getOrNull()?.firstOrNull()   // the server lists newest first
                _report.value = latest
                _reportMessage.value = when {
                    latest != null   -> null
                    result.isSuccess -> "No reports yet. Record a session; its report appears here once the server has analysed it."
                    else             -> "Can't reach the server (${result.exceptionOrNull()?.message ?: "unknown error"}). Check the server address in Settings."
                }
                latest?.let { _evaluation.value = repository.getEvaluation(it.sessionId).getOrNull() }
            } else {
                val result = repository.getReport(sessionId)
                _report.value = result.getOrNull()
                if (result.isSuccess) _evaluation.value = repository.getEvaluation(sessionId).getOrNull()
                if (result.isFailure) {
                    val why = result.exceptionOrNull()?.message.orEmpty()
                    _reportMessage.value = when {
                        why.contains("failed", ignoreCase = true) && why.contains("FAILED") ->
                            "The AI analysis of $sessionId failed on the server. Check orchestrator.log in its session folder."
                        why.contains("Can't reach") -> "Can't reach the server. Check the server address in Settings."
                        else -> "No report for $sessionId yet. The server is still analysing it; try again in a few minutes."
                    }
                }
            }
        }
    }

    /** Runs the AI analysis again for this lecture (keeps the recording, replaces the report). */
    fun reprocess(sessionId: String) {
        viewModelScope.launch {
            val result = repository.reprocessSession(sessionId)
            _report.value = null
            _evaluation.value = null
            _reportMessage.value = result.exceptionOrNull()?.message
                ?: "Analysis restarted for $sessionId. The new report appears here in a few minutes."
        }
    }

    private var liveJob: kotlinx.coroutines.Job? = null

    /** Polls the server for the latest board text / speech of this session while the screen is open. */
    fun startLiveProcessing(sessionId: String) {
        liveJob?.cancel()
        liveJob = viewModelScope.launch {
            while (true) {
                repository.getLiveFrame(sessionId).getOrNull()?.let { _liveFrame.value = it }
                delay(3000L)
            }
        }
    }


}
