package com.edge.smartboard.viewmodel

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.work.WorkInfo
import androidx.work.WorkManager
import com.edge.smartboard.models.AppCatalog
import com.edge.smartboard.models.CatalogSubject
import com.edge.smartboard.models.RecordingState
import com.edge.smartboard.models.UserInfo
import com.edge.smartboard.repository.EdgeRepository
import com.edge.smartboard.ui.capture.ScreenCaptureService
import com.edge.smartboard.worker.UploadWorker
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import javax.inject.Inject

/** What the teacher picked from the admin's lists. Nothing is typed: every field is a drop-down choice. */
data class RecordForm(
    val subjectId: String = "",
    val topicId: String = "",
    val classRoom: String = ""
)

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

    /** The signed-in account. Only staff may use this app; admins and heads of department use the website. */
    val user: StateFlow<UserInfo?> = repository.currentUserFlow()
        .stateIn(viewModelScope, SharingStarted.Eagerly, null)

    /** Subjects, topics and classes the admin set up for this teacher; null until loaded. */
    private val _catalog = MutableStateFlow<AppCatalog?>(null)
    val catalog: StateFlow<AppCatalog?> = _catalog.asStateFlow()

    private val _catalogError = MutableStateFlow<String?>(null)
    val catalogError: StateFlow<String?> = _catalogError.asStateFlow()

    private val _form = MutableStateFlow(RecordForm())
    val form: StateFlow<RecordForm> = _form.asStateFlow()

    /** Message from the password dialog (null = nothing to show). */
    private val _passwordMessage = MutableStateFlow<String?>(null)
    val passwordMessage: StateFlow<String?> = _passwordMessage.asStateFlow()

    init {
        loadCatalog()
    }

    /** Fetches the lists (and the latest account flags, e.g. "must change password") from the server. */
    fun loadCatalog() {
        viewModelScope.launch {
            _catalogError.value = null
            repository.refreshCurrentUser()
            repository.getCatalog().fold(
                onSuccess = { c ->
                    _catalog.value = c
                    // Keep the choice if it is still valid; the only subject / class is chosen for them.
                    val f = _form.value
                    val sub = c.subjects.firstOrNull { it.id == f.subjectId } ?: c.subjects.singleOrNull()
                    _form.value = RecordForm(
                        subjectId = sub?.id.orEmpty(),
                        topicId = sub?.topics?.firstOrNull { it.id == f.topicId }?.id.orEmpty(),
                        classRoom = c.classrooms.firstOrNull { it == f.classRoom } ?: c.classrooms.singleOrNull().orEmpty()
                    )
                },
                onFailure = { _catalogError.value = it.message ?: "Could not load your subjects" }
            )
        }
    }

    fun selectedSubject(): CatalogSubject? = _catalog.value?.subjects?.firstOrNull { it.id == _form.value.subjectId }

    fun selectSubject(id: String) {
        val sub = _catalog.value?.subjects?.firstOrNull { it.id == id }
        // Changing the subject clears the topic (topics belong to one subject).
        _form.value = _form.value.copy(subjectId = id, topicId = sub?.topics?.singleOrNull()?.id.orEmpty())
    }

    fun selectTopic(id: String) { _form.value = _form.value.copy(topicId = id) }

    fun selectClass(name: String) { _form.value = _form.value.copy(classRoom = name) }

    /** Ready to record: a subject, its topic (when it has topics) and a class (when the admin defined classes). */
    fun isFormComplete(): Boolean {
        val c = _catalog.value ?: return false
        val sub = selectedSubject() ?: return false
        val f = _form.value
        return (sub.topics.isEmpty() || f.topicId.isNotBlank()) && (c.classrooms.isEmpty() || f.classRoom.isNotBlank())
    }

    /** The details sent with the recording. The teacher is the signed-in account; the rest comes from the lists. */
    private fun metadataJson(): String {
        val sub = selectedSubject()
        val f = _form.value
        return org.json.JSONObject().apply {
            put("teacherName", user.value?.name.orEmpty())
            put("subjectId", sub?.id.orEmpty())
            put("subject", sub?.name.orEmpty())
            put("topicId", f.topicId)
            put("topic", sub?.topics?.firstOrNull { it.id == f.topicId }?.name.orEmpty())
            put("classRoom", f.classRoom)
            put("department", sub?.department.orEmpty())
            put("year", sub?.year ?: 0)
        }.toString()
    }

    fun changePassword(old: String, new: String, onDone: (Boolean) -> Unit) {
        viewModelScope.launch {
            val r = repository.changePassword(old, new)
            if (r.isSuccess) repository.refreshCurrentUser()
            _passwordMessage.value = if (r.isSuccess) null else (r.exceptionOrNull()?.message ?: "Could not change the password")
            onDone(r.isSuccess)
        }
    }

    fun clearPasswordMessage() { _passwordMessage.value = null }

    // ── Upload an already-recorded video (or audio) instead of recording now ──
    fun uploadRecording(uri: Uri) {
        if (!isFormComplete()) return
        viewModelScope.launch {
            _uploadStatus.value = "Preparing the file..."
            val prepared = withContext(Dispatchers.IO) {
                runCatching {
                    val resolver = appContext.contentResolver
                    val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                        if (c.moveToFirst()) c.getString(0) else null
                    }.orEmpty()
                    val ext = name.substringAfterLast('.', "").lowercase().ifBlank {
                        when {
                            resolver.getType(uri)?.startsWith("audio/") == true -> "m4a"
                            else -> "mp4"
                        }
                    }
                    val dir = appContext.getExternalFilesDir(null) ?: appContext.filesDir
                    // "capture_<time>" keeps the id scheme the upload screen already follows (SID-<time>)
                    val file = File(dir, "capture_${System.currentTimeMillis()}.$ext")
                    resolver.openInputStream(uri)!!.use { input -> file.outputStream().use { input.copyTo(it) } }
                    var seconds = 0L
                    runCatching {
                        val r = android.media.MediaMetadataRetriever()
                        r.setDataSource(file.absolutePath)
                        seconds = (r.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L) / 1000
                        r.release()
                    }
                    val meta = org.json.JSONObject(metadataJson()).apply {
                        put("source", "video_upload")
                        put("durationSeconds", seconds)
                        put("timestamp", System.currentTimeMillis())
                    }.toString()
                    file to meta
                }
            }
            val (file, meta) = prepared.getOrElse {
                _uploadStatus.value = "Could not read that file: ${it.message ?: "unknown error"}"
                return@launch
            }
            val sid = UploadWorker.sessionIdFor(file.absolutePath)
            UploadWorker.enqueue(appContext, sid, file.absolutePath, meta)
            followUpload(sid)
        }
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
            putExtra(ScreenCaptureService.EXTRA_METADATA, metadataJson())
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
                            "The server is now analysing the lecture."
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
