package com.edge.smartboard.viewmodel

import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.edge.smartboard.models.RecordingState
import com.edge.smartboard.repository.EdgeRepository
import com.edge.smartboard.ui.capture.ScreenCaptureService
import com.edge.smartboard.worker.UploadWorker
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
class CaptureViewModel @Inject constructor(
    private val repository: EdgeRepository,
    @ApplicationContext private val appContext: Context
) : ViewModel() {

    private val _recordingState = MutableStateFlow(RecordingState())
    val recordingState: StateFlow<RecordingState> = _recordingState.asStateFlow()

    private var pollingJob: Job? = null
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
        }
        ScreenCaptureService.savedFilePath = null   // so stopRecording() can tell when the new zip is ready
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

        // Give the service a short window to finish writing the file, then read state
        viewModelScope.launch {
            // The service converts audio to WAV and builds the .zip *after* isRunning turns false,
            // so wait for savedFilePath instead (up to 60 s for long lectures).
            var waited = 0
            while (ScreenCaptureService.savedFilePath == null && waited < 60_000) {
                delay(200L)
                waited += 200
            }

            val savedPath     = ScreenCaptureService.savedFilePath
            val duration      = ScreenCaptureService.durationSeconds
            val size          = ScreenCaptureService.fileSizeBytes

            Log.d(TAG, "After stop: path=$savedPath, duration=$duration, size=$size")

            _recordingState.value = RecordingState(
                isRecording     = false,
                isPaused        = false,
                savedFilePath   = savedPath,
                durationSeconds = duration,
                fileSizeBytes   = size
            )

            // Hand the capture to the background UploadWorker -> edge_server -> AI pipeline
            savedPath?.let { enqueueUpload(it) }
        }
    }

    private fun enqueueUpload(zipPath: String) {
        val sessionId = "SID-" + java.io.File(zipPath).nameWithoutExtension.removePrefix("capture_")
        Log.d(TAG, "Queueing upload of $zipPath as $sessionId")
        UploadWorker.enqueue(appContext, sessionId, zipPath)
    }

    // ── Poll service for live state ──────────────────────────────
    private fun startPolling() {
        pollingJob?.cancel()
        pollingJob = viewModelScope.launch {
            while (true) {
                delay(500L)
                if (!ScreenCaptureService.isRunning) {
                    // Service stopped externally (e.g. notification button)
                    Log.d(TAG, "Service stopped externally — waiting for the zip")
                    var waited = 0
                    while (ScreenCaptureService.savedFilePath == null && waited < 60_000) {
                        delay(200L)
                        waited += 200
                    }
                    val savedPath = ScreenCaptureService.savedFilePath
                    _recordingState.value = _recordingState.value.copy(
                        isRecording     = false,
                        isPaused        = false,
                        savedFilePath   = savedPath,
                        durationSeconds = ScreenCaptureService.durationSeconds,
                        fileSizeBytes   = ScreenCaptureService.fileSizeBytes
                    )
                    savedPath?.let { enqueueUpload(it) }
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
        // Reset the projection data so user must re-grant on next start
        projectionData       = null
        projectionResultCode = 0
    }

    override fun onCleared() {
        super.onCleared()
        pollingJob?.cancel()
    }
}
