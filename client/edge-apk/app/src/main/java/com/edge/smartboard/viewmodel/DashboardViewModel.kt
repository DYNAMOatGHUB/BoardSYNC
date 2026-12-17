package com.edge.smartboard.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.edge.smartboard.models.*
import com.edge.smartboard.repository.EdgeRepository
import com.edge.smartboard.ui.capture.ScreenCaptureService
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
class DashboardViewModel @Inject constructor(
    private val repository: EdgeRepository
) : ViewModel() {

    private val _dashboardState = MutableStateFlow(DashboardState())
    val dashboardState: StateFlow<DashboardState> = _dashboardState.asStateFlow()

    private val _systemMetrics = MutableStateFlow(SystemMetrics())
    val systemMetrics: StateFlow<SystemMetrics> = _systemMetrics.asStateFlow()

    private val _adminDashboard = MutableStateFlow(AdminDashboard())
    val adminDashboard: StateFlow<AdminDashboard> = _adminDashboard.asStateFlow()

    private val _notifications = MutableStateFlow<List<AppNotification>>(emptyList())
    val notifications: StateFlow<List<AppNotification>> = _notifications.asStateFlow()

    init {
        startPolling()
    }

    private fun startPolling() {
        viewModelScope.launch {
            while (true) {
                refreshDashboard()      // suspends until done, so slow requests never pile up
                delay(5000L)
            }
        }
    }

    /**
     * Shows only real numbers from the server. If the server can't be reached the last good
     * values stay on screen (they used to be replaced by random numbers every 5 s, which made
     * the dashboard jump around).
     */
    private suspend fun refreshDashboard() {
        val started = System.currentTimeMillis()
        val statusResult = repository.getSystemStatus()
        val pingMs = System.currentTimeMillis() - started
        statusResult.getOrNull()?.let { _systemMetrics.value = it }

        repository.getAdminDashboard().getOrNull()?.let { _adminDashboard.value = it }

        _dashboardState.value = _dashboardState.value.copy(
            screenCaptureActive = ScreenCaptureService.isRunning,
            networkHealthMs     = if (statusResult.isSuccess) pingMs else 0L,
            gpuStatus           = _systemMetrics.value.gpuPercent / 100f,
            schoolName          = if (statusResult.isSuccess) "Server connected" else "Server offline"
        )
    }

    fun updateCaptureStatus(active: Boolean) {
        _dashboardState.value = _dashboardState.value.copy(screenCaptureActive = active)
    }

    fun updateAudioStatus(active: Boolean) {
        _dashboardState.value = _dashboardState.value.copy(audioRecordingActive = active)
    }

    fun updateSessionDuration(seconds: Long) {
        _dashboardState.value = _dashboardState.value.copy(sessionDurationSeconds = seconds)
    }

    fun addNotification(notification: AppNotification) {
        _notifications.value = listOf(notification) + _notifications.value
        _dashboardState.value = _dashboardState.value.copy(
            notifications = _notifications.value.count { !it.isRead }
        )
    }

    fun markAllRead() {
        _notifications.value = _notifications.value.map { it.copy(isRead = true) }
        _dashboardState.value = _dashboardState.value.copy(notifications = 0)
    }
}
