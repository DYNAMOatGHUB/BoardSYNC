package com.edge.smartboard.network

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import com.edge.smartboard.BuildConfig
import com.edge.smartboard.repository.EdgeRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton

enum class ServerState { CHECKING, ONLINE, OFFLINE }

data class ConnectionStatus(
    val state: ServerState = ServerState.CHECKING,
    /** host:port the app talks to, for messages. */
    val server: String = "",
    val lastOnlineMs: Long = 0L,
    val error: String? = null,
    /** true for a few seconds after the server came back, so the UI can say so. */
    val justReconnected: Boolean = false
)

/**
 * Watches the link to the BoardSYNC server while the app is on screen: pings it every 10 s when online
 * and every 4 s when not, so the UI can show "server offline" and recover by itself when it returns.
 * Uploads are unaffected: WorkManager holds them and retries once the network/server is back.
 */
@Singleton
class ConnectionMonitor @Inject constructor(
    client: OkHttpClient,
    private val dataStore: DataStore<Preferences>
) {
    // Same client (so the same server-address rules apply), with short timeouts for a quick verdict.
    private val pingClient = client.newBuilder()
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(4, TimeUnit.SECONDS)
        .writeTimeout(4, TimeUnit.SECONDS)
        .build()

    private val _status = MutableStateFlow(ConnectionStatus())
    val status: StateFlow<ConnectionStatus> = _status.asStateFlow()

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val lock = Mutex()
    private var loop: Job? = null

    fun start() {
        if (loop?.isActive == true) return
        loop = scope.launch {
            while (isActive) {
                checkNow()
                delay(if (_status.value.state == ServerState.ONLINE) 10_000L else 4_000L)
            }
        }
    }

    fun stop() {
        loop?.cancel()
        loop = null
    }

    /** Check right away (Retry button, or after the server address changed). */
    fun retry() {
        scope.launch { checkNow() }
    }

    private suspend fun serverUrl(): String {
        val saved = dataStore.data.firstOrNull()?.get(EdgeRepository.KEY_SERVER)
        return (saved?.takeIf { it.isNotBlank() } ?: BuildConfig.BASE_URL).trimEnd('/') + "/"
    }

    private suspend fun checkNow(): Unit = lock.withLock {
        val url = serverUrl()
        val label = url.removePrefix("http://").removePrefix("https://").trimEnd('/')
        val before = _status.value
        val error: String? = try {
            pingClient.newCall(Request.Builder().url(url).get().build()).execute().use { r ->
                if (r.isSuccessful) null else "server answered ${r.code}"
            }
        } catch (e: Exception) {
            e.message ?: e.javaClass.simpleName
        }
        if (error == null) {
            val back = before.state == ServerState.OFFLINE
            _status.value = ConnectionStatus(ServerState.ONLINE, label, System.currentTimeMillis(), null, back)
            if (back) scope.launch {
                delay(3_000L)
                _status.value = _status.value.copy(justReconnected = false)
            }
        } else {
            _status.value = before.copy(state = ServerState.OFFLINE, server = label, error = error, justReconnected = false)
        }
        Unit
    }
}
