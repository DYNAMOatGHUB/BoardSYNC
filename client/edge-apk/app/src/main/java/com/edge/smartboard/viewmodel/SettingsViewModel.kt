package com.edge.smartboard.viewmodel

import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.edge.smartboard.models.UserInfo
import com.edge.smartboard.repository.EdgeRepository
import com.edge.smartboard.ui.capture.ScreenCaptureService
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import javax.inject.Inject

/**
 * Settings that are actually used: capture quality / frame rate (read by ScreenCaptureService),
 * Wi-Fi-only uploads (read by UploadWorker), local recordings on the board, and the password.
 */
@HiltViewModel
class SettingsViewModel @Inject constructor(
    private val repository: EdgeRepository,
    @ApplicationContext private val appContext: Context
) : ViewModel() {

    private val prefs = appContext.getSharedPreferences(ScreenCaptureService.PREFS, Context.MODE_PRIVATE)

    val currentUser: StateFlow<UserInfo?> = repository.currentUserFlow()
        .stateIn(viewModelScope, SharingStarted.Eagerly, null)

    private val _quality = MutableStateFlow(prefs.getString(ScreenCaptureService.PREF_QUALITY, "1080p") ?: "1080p")
    val quality: StateFlow<String> = _quality.asStateFlow()

    private val _fps = MutableStateFlow(prefs.getInt(ScreenCaptureService.PREF_FPS, 1))
    val fps: StateFlow<Int> = _fps.asStateFlow()

    private val _wifiOnly = MutableStateFlow(prefs.getBoolean(ScreenCaptureService.PREF_WIFI_ONLY, false))
    val wifiOnly: StateFlow<Boolean> = _wifiOnly.asStateFlow()

    /** Bytes used by recordings still on the board (waiting to upload, or failed). */
    private val _localBytes = MutableStateFlow(0L)
    val localBytes: StateFlow<Long> = _localBytes.asStateFlow()

    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message.asStateFlow()

    init {
        refreshStorage()
        // Pick up subject/department changes an admin made since login.
        viewModelScope.launch { repository.refreshCurrentUser() }
    }

    fun setQuality(value: String) {
        _quality.value = value
        prefs.edit().putString(ScreenCaptureService.PREF_QUALITY, value).apply()
    }

    fun setFps(value: Int) {
        _fps.value = value.coerceIn(1, 5)
        prefs.edit().putInt(ScreenCaptureService.PREF_FPS, _fps.value).apply()
    }

    fun setWifiOnly(value: Boolean) {
        _wifiOnly.value = value
        prefs.edit().putBoolean(ScreenCaptureService.PREF_WIFI_ONLY, value).apply()
    }

    private fun localFiles(): List<File> {
        val root = appContext.getExternalFilesDir(null) ?: return emptyList()
        return root.listFiles().orEmpty().filter {
            it.name.startsWith("capture_") || it.name == "audio"
        }
    }

    fun refreshStorage() {
        viewModelScope.launch {
            _localBytes.value = withContext(Dispatchers.IO) {
                localFiles().sumOf { f -> f.walkTopDown().filter { it.isFile }.sumOf { it.length() } }
            }
        }
    }

    fun deleteLocalRecordings() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { localFiles().forEach { it.deleteRecursively() } }
            _message.value = "Local recordings deleted."
            refreshStorage()
        }
    }

    fun changePassword(old: String, new: String, onDone: (Boolean) -> Unit) {
        viewModelScope.launch {
            val result = repository.changePassword(old, new)
            _message.value = result.getOrNull()?.message ?: result.exceptionOrNull()?.message
            onDone(result.isSuccess)
        }
    }

    fun clearMessage() {
        _message.value = null
    }
}
