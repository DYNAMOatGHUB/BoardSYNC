package com.edge.smartboard.viewmodel

import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.work.WorkInfo
import androidx.work.WorkManager
import com.edge.smartboard.models.LectureInfo
import com.edge.smartboard.models.RecordingState
import com.edge.smartboard.repository.EdgeRepository
import com.edge.smartboard.ui.capture.ScreenCaptureService
import com.edge.smartboard.worker.UploadWorker
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

@HiltViewModel
class CaptureViewModel @Inject constructor(
    private val repository: EdgeRepository,
    @ApplicationContext private val appContext: Context
) : ViewModel() {

    private val _recordingState = MutableStateFlow(RecordingState())
    val recordingState: StateFlow<RecordingState> = _recordingState.asStateFlow()

    /** What happened to the last recording after Stop: saving, uploading, uploaded or failed. */
    private val _uploadStatus = MutableStateFlow<String?>(null)
    val uploadStatus: StateFlow<String?> = _uploadStatus.asStateFlow()

    private var pollingJob: Job? = null
    private var uploadWatchJob: Job? = null

    /** Teacher / subject / topic for the next recording. Pre-filled from the logged-in account. */
    private val _lectureInfo = MutableStateFlow(LectureInfo())
    val lectureInfo: StateFlow<LectureInfo> = _lectureInfo.asStateFlow()

    init {
        viewModelScope.launch {
            val user = repository.getCurrentUser()
            if (user != null && _lectureInfo.value.teacherName.isBlank()) {
                _lectureInfo.value = _lectureInfo.value.copy(
                    teacherName = if (user.role == "teacher") user.name else "",
                    subject     = user.subject.orEmpty(),
                    department  = user.department.orEmpty()
                )
            }
        }
    }

    fun setLectureInfo(info: LectureInfo) {
        _lectureInfo.value = info
    }
    private var projectionData: Intent? = null
    private var projectionResultCode: Int = 0

    companion object {
        private const val TAG = "CaptureVM"
    }

    // ── Projection grant ─────────────────────────────────────────
    fun onProjectionGranted(resultCode: Int, data: Intent) {
        projectionResultCode = resultCode
        projectionData = data
    }

    // ── Start recording ──────────────────────────────────────────
    fun startRecording() {
        val data = projectionData ?: run {
            Log.e(TAG, "startRecording() called without projection data")
            return
        }
        val intent = Intent(appContext, ScreenCaptureService::class.java).apply {
            putExtra("resultCode", projectionResultCode)
            putExtra("data", data)
            val info = _lectureInfo.value
            putExtra(ScreenCaptureService.EXTRA_METADATA, org.json.JSONObject().apply {
                put("teacherName", info.teacherName.trim())
                put("subject", info.subject.trim())
                put("topic", info.topic.trim())
                put("classRoom", info.classRoom.trim())
                put("department", info.department.trim())
            }.toString())
        }
        ScreenCaptureService.savedFilePath = null   // so stopRecording() can tell when the new zip is ready
        ScreenCaptureService.lastError = null
        uploadWatchJob?.cancel()
        _uploadStatus.value = null
        appContext.startForegroundService(intent)
        _recordingState.value = RecordingState(isRecording = true, isPaused = false)
        startPolling()
    }

    // ── Stop recording ───────────────────────────────────────────
    fun stopRecording() {
        Log.d(TAG, "stopRecording() called")
        pollingJob?.cancel()

        // Send ACTION_STOP so the service stops gracefully (calls stopRecordingAndSelf)
        val stopIntent = Intent(appContext, ScreenCaptureService::class.java).apply {
            action = ScreenCaptureService.ACTION_STOP
        }
        appContext.startService(stopIntent)

        _recordingState.value = _recordingState.value.copy(isRecording = false, isPaused = false)
        viewModelScope.launch { waitForZipAndFollowUpload() }
    }

    /**
     * The service converts the audio to WAV, builds the .zip and queues the UploadWorker itself
     * (so the upload happens even if this screen is closed). Here we only wait for the zip and then
     * follow the worker, so the screen can say whether the upload really reached the server.
     */
    private suspend fun waitForZipAndFollowUpload() {
        _uploadStatus.value = "Saving recording..."
        var waited = 0
        while (ScreenCaptureService.savedFilePath == null && ScreenCaptureService.lastError == null && waited < 120_000) {
            delay(200L)
            waited += 200
        }

        val savedPath = ScreenCaptureService.savedFilePath
        Log.d(TAG, "After stop: path=$savedPath, error=${ScreenCaptureService.lastError}")
        _recordingState.value = RecordingState(
            isRecording     = false,
            isPaused        = false,
            savedFilePath   = savedPath,
            durationSeconds = ScreenCaptureService.durationSeconds,
            fileSizeBytes   = ScreenCaptureService.fileSizeBytes
        )

        if (savedPath == null) {
            _uploadStatus.value = ScreenCaptureService.lastError ?: "The recording could not be saved."
            return
        }
        followUpload(UploadWorker.sessionIdFor(savedPath))
    }

    private fun followUpload(sessionId: String) {
        uploadWatchJob?.cancel()
        uploadWatchJob = viewModelScope.launch {
            val workManager = WorkManager.getInstance(appContext)
            while (true) {
                val info = withContext(Dispatchers.IO) {
                    workManager.getWorkInfosForUniqueWork(UploadWorker.uniqueName(sessionId)).get().firstOrNull()
                }
                if (info != null) {
                    _uploadStatus.value = when (info.state) {
                        WorkInfo.State.ENQUEUED ->
                            if (info.runAttemptCount == 0) "Upload queued (waiting for network)..."
                            else "Upload failed, retrying soon (attempt ${info.runAttemptCount + 1})..."
                        WorkInfo.State.RUNNING   -> "Uploading $sessionId to the server..."
                        WorkInfo.State.SUCCEEDED -> "Uploaded ${info.outputData.getString(UploadWorker.KEY_SERVER_SID) ?: sessionId}. " +
                            "The server is analysing it; the report appears under Reports when done."
                        WorkInfo.State.FAILED    -> "Upload failed: " +
                            (info.outputData.getString(UploadWorker.KEY_ERROR) ?: "check the server address and that the server is running")
                        WorkInfo.State.BLOCKED   -> "Upload waiting..."
                        WorkInfo.State.CANCELLED -> "Upload cancelled"
                    }
                    if (info.state.isFinished) break
                }
                delay(1_000L)
            }
        }
    }

    // ── Poll service for live state ──────────────────────────────
    private fun startPolling() {
        pollingJob?.cancel()
        pollingJob = viewModelScope.launch {
            // The service starts asynchronously: wait until it reports running before treating
            // "not running" as "stopped from the notification".
            var waited = 0
            while (!ScreenCaptureService.isRunning && waited < 10_000) {
                delay(200L)
                waited += 200
            }
            if (!ScreenCaptureService.isRunning) {
                Log.e(TAG, "Capture service did not start")
                _recordingState.value = RecordingState()
                _uploadStatus.value = "Screen capture could not start. Please try again."
                return@launch
            }
            while (true) {
                delay(500L)
                if (!ScreenCaptureService.isRunning) {
                    // Service stopped externally (e.g. notification button)
                    Log.d(TAG, "Service stopped externally — waiting for the zip")
                    waitForZipAndFollowUpload()
                    break
                }
                _recordingState.value = _recordingState.value.copy(
                    durationSeconds  = ScreenCaptureService.durationSeconds,
                    fileSizeBytes    = ScreenCaptureService.fileSizeBytes
                )
            }
        }
    }

    // ── Reset after viewing saved file ───────────────────────────
    fun resetSavedFile() {
        _recordingState.value = RecordingState()
        ScreenCaptureService.savedFilePath    = null
        ScreenCaptureService.durationSeconds  = 0L
        ScreenCaptureService.fileSizeBytes    = 0L
        ScreenCaptureService.lastError        = null
        uploadWatchJob?.cancel()
        _uploadStatus.value = null
        // Reset the projection data so user must re-grant on next start
        projectionData       = null
        projectionResultCode = 0
    }

    override fun onCleared() {
        super.onCleared()
        pollingJob?.cancel()
    }
}
