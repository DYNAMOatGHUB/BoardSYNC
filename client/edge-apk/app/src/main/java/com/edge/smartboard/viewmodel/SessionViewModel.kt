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

    private val _uploadState = MutableStateFlow(UploadState())
    val uploadState: StateFlow<UploadState> = _uploadState.asStateFlow()

    private val _selectedSession = MutableStateFlow<Session?>(null)
    val selectedSession: StateFlow<Session?> = _selectedSession.asStateFlow()

    private val _report = MutableStateFlow<Report?>(null)
    val report: StateFlow<Report?> = _report.asStateFlow()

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
        
        // Construct path to the generated zip file (assuming it's in cacheDir)
        val filePath = context.cacheDir.absolutePath + "/${session.sessionId}.zip"
        
        // Enqueue the WorkManager task
        UploadWorker.enqueue(context, session.sessionId, filePath)
        
        // In a real app, we would observe WorkManager's LiveData/Flow here.
        // For now, we assume the worker takes over and we mark the session.
        viewModelScope.launch {
            val updated = session.copy(status = SessionStatus.UPLOADED)
            repository.updateSession(updated)
            _uploadState.value = UploadState(isUploading = false, progressPercent = 100)
        }
    }

    fun cancelUpload() {
        _uploadState.value = UploadState()
    }

    fun retryUpload(session: Session) = startUpload(session)

    fun loadReport(sessionId: String) {
        viewModelScope.launch {
            val result = repository.getReport(sessionId)
            _report.value = result.getOrNull()
        }
    }

    fun startLiveProcessing(sessionId: String) {
        // Live processing is handled by the server. 
        // A real implementation would connect to a WebSocket or SSE stream here.
    }


}
