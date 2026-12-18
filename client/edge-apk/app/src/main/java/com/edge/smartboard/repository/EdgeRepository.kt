package com.edge.smartboard.repository

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.edge.smartboard.api.EdgeApiService
import com.edge.smartboard.database.SessionDao
import com.edge.smartboard.models.*
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.flow.map
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class EdgeRepository @Inject constructor(
    private val api: EdgeApiService,
    private val sessionDao: SessionDao,
    private val dataStore: DataStore<Preferences>
) {

    companion object {
        val KEY_TOKEN  = stringPreferencesKey("auth_token")
        val KEY_EMAIL  = stringPreferencesKey("email")
        val KEY_USER   = stringPreferencesKey("user_json")
        val KEY_SERVER = stringPreferencesKey("server_url")
    }

    // ── Auth ──────────────────────────────────────────────
    suspend fun login(email: String, password: String): Result<LoginResponse> {
        return try {
            val response = api.login(LoginRequest(email, password))
            if (response.isSuccessful) {
                val body = response.body()!!
                saveToken(body.access_token)
                saveUser(body.user)
                Result.success(body)
            } else if (response.code() == 401) {
                Result.failure(Exception("Invalid email or password"))
            } else {
                // The server explains itself ("The app is for staff...", "Too many wrong passwords...").
                val detail = runCatching {
                    gson.fromJson(response.errorBody()?.string(), ApiError::class.java)?.detail
                }.getOrNull()
                Result.failure(Exception(detail ?: "Network Error: ${response.code()}"))
            }
        } catch (e: Exception) {
            Result.failure(Exception("Network Error: Unable to connect"))
        }
    }

    suspend fun saveToken(token: String) {
        dataStore.edit { it[KEY_TOKEN] = token }
    }

    suspend fun getToken(): String? {
        return dataStore.data.map { it[KEY_TOKEN] }.firstOrNull()
    }

    private val gson = com.google.gson.Gson()

    suspend fun saveUser(user: UserInfo) {
        dataStore.edit { it[KEY_USER] = gson.toJson(user) }
    }

    /** The logged-in account (name, role, subject), as the server returned it at login. */
    fun currentUserFlow(): Flow<UserInfo?> = dataStore.data.map { prefs ->
        prefs[KEY_USER]?.let { runCatching { gson.fromJson(it, UserInfo::class.java) }.getOrNull() }
    }

    suspend fun getCurrentUser(): UserInfo? = currentUserFlow().firstOrNull()

    suspend fun logout() {
        // Tell the server to forget the token too (ignored when offline).
        runCatching { getToken()?.let { api.logout("Bearer $it") } }
        dataStore.edit {
            it.remove(KEY_TOKEN)
            it.remove(KEY_EMAIL)
            it.remove(KEY_USER)
        }
    }

    fun isLoggedIn(): Flow<Boolean> = dataStore.data.map { it[KEY_TOKEN] != null }

    // ── Server URL ────────────────────────────────────────
    suspend fun saveServerUrl(url: String) {
        // Blank = use the address built into the app.
        dataStore.edit { if (url.isBlank()) it.remove(KEY_SERVER) else it[KEY_SERVER] = url.trim().trimEnd('/') + "/" }
    }

    suspend fun getServerUrl(): String =
        dataStore.data.map { it[KEY_SERVER] ?: "" }.firstOrNull() ?: ""

    fun getServerUrlFlow(): Flow<String> =
        dataStore.data.map { it[KEY_SERVER] ?: "" }

    // ── Sessions ──────────────────────────────────────────
    fun getAllSessions(): Flow<List<Session>> = sessionDao.getAllSessions()

    suspend fun saveSession(session: Session) = sessionDao.insertSession(session)

    suspend fun updateSession(session: Session) = sessionDao.updateSession(session)

    suspend fun deleteSession(session: Session) = sessionDao.deleteSession(session)

    // ── Upload ────────────────────────────────────────────
    suspend fun uploadSession(zipFile: File, sessionId: String, metadataJson: String): Result<UploadResponse> {
        return try {
            val token = "Bearer ${getToken()}"
            val requestFile = zipFile.asRequestBody("application/zip".toMediaTypeOrNull())
            val filePart = MultipartBody.Part.createFormData("file", zipFile.name, requestFile)
            val sidPart = sessionId.toRequestBody("text/plain".toMediaTypeOrNull())
            val metaPart = metadataJson.toRequestBody("application/json".toMediaTypeOrNull())
            val response = api.uploadSession(token, filePart, sidPart, metaPart)
            if (response.isSuccessful) {
                Result.success(response.body()!!)
            } else {
                Result.failure(Exception("Upload failed: ${response.code()}"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    // ── Reports ───────────────────────────────────────────
    suspend fun getReport(sessionId: String): Result<Report> = call("Loading report") { api.getReport(it, sessionId) }

    /** Everything the AI produced for a lecture (agent outputs, transcript size, board frames). */
    suspend fun getEvaluation(sessionId: String): Result<SessionEvaluation> =
        call("Loading evaluation") { api.getEvaluation(it, sessionId) }

    suspend fun getLiveFrame(sessionId: String): Result<LiveFrame> {
        return try {
            val token = "Bearer ${getToken()}"
            val response = api.getLiveFrame(token, sessionId)
            val body = response.body()
            if (response.isSuccessful && body != null) Result.success(body)
            else Result.failure(Exception("Live frame fetch failed: ${response.code()}"))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun getReports(): Result<List<Report>> {
        return try {
            val token = "Bearer ${getToken()}"
            val response = api.getReports(token)
            if (response.isSuccessful) Result.success(response.body()!!)
            else Result.failure(Exception("Reports fetch failed: ${response.code()}"))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    // ── System Status ─────────────────────────────────────
    suspend fun getSystemStatus(): Result<SystemMetrics> {
        return try {
            val token = "Bearer ${getToken()}"
            val response = api.getStatus(token)
            if (response.isSuccessful) Result.success(response.body()!!)
            else Result.failure(Exception("Status fetch failed: ${response.code()}"))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    // ── Admin Dashboard ───────────────────────────────────
    suspend fun getAdminDashboard(): Result<AdminDashboard> {
        return try {
            val token = "Bearer ${getToken()}"
            val response = api.getDashboard(token)
            if (response.isSuccessful) Result.success(response.body()!!)
            else Result.failure(Exception("Dashboard fetch failed: ${response.code()}"))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    // ── History ───────────────────────────────────────────
    suspend fun getHistory(page: Int = 0): Result<List<HistoryItem>> {
        return try {
            val token = "Bearer ${getToken()}"
            val response = api.getHistory(token, page)
            if (response.isSuccessful) Result.success(response.body()!!)
            else Result.failure(Exception("History fetch failed: ${response.code()}"))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    /** Runs one authorised call and turns HTTP errors into a readable message (the server's "detail"). */
    private suspend fun <T> call(what: String, block: suspend (String) -> retrofit2.Response<T>): Result<T> {
        return try {
            val response = block("Bearer ${getToken()}")
            val body = response.body()
            if (response.isSuccessful && body != null) {
                Result.success(body)
            } else {
                val detail = runCatching {
                    gson.fromJson(response.errorBody()?.string(), ApiError::class.java)?.detail
                }.getOrNull()
                Result.failure(Exception(detail ?: "$what failed (${response.code()})"))
            }
        } catch (e: Exception) {
            Result.failure(Exception("Can't reach the server: ${e.message ?: e.javaClass.simpleName}"))
        }
    }

    // ── Server sessions / teachers / notifications ───────
    suspend fun getServerSessions(): Result<List<Session>> = call("Loading sessions") { api.getSessions(it) }

    suspend fun reprocessSession(sessionId: String): Result<SimpleResponse> =
        call("Restarting analysis") { api.reprocessSession(it, sessionId) }

    suspend fun getTeachers(): Result<List<TeacherSummary>> = call("Loading teachers") { api.getTeachers(it) }

    suspend fun getNotifications(): Result<List<AppNotification>> =
        call("Loading notifications") { api.getNotifications(it) }

    suspend fun markNotificationsRead(): Result<SimpleResponse> =
        call("Marking notifications read") { api.markNotificationsRead(it) }

    /** The subjects (with topics), and classes this teacher may pick before recording. */
    suspend fun getCatalog(): Result<AppCatalog> = call("Loading subjects") { api.getCatalog(it) }

    // ── Accounts ──────────────────────────────────────────
    suspend fun refreshCurrentUser(): Result<UserInfo> =
        call("Loading account") { api.me(it) }.onSuccess { saveUser(it) }

    suspend fun changePassword(old: String, new: String): Result<SimpleResponse> =
        call("Changing password") { api.changePassword(it, ChangePasswordRequest(old, new)) }

    suspend fun listUsers(): Result<List<UserInfo>> = call("Loading accounts") { api.listUsers(it) }

    suspend fun createUser(request: CreateUserRequest): Result<UserInfo> =
        call("Creating account") { api.createUser(it, request) }

    suspend fun deleteUser(email: String): Result<SimpleResponse> =
        call("Deleting account") { api.deleteUser(it, email) }

    // ── Storage utils ─────────────────────────────────────
    suspend fun getTotalSessions() = sessionDao.getTotalCount()
    suspend fun getTotalStorage() = sessionDao.getTotalStorageBytes() ?: 0L

    // ── Teacher Analysis Upload ────────────────────────────
    suspend fun uploadTeacherSession(
        videoFile: java.io.File,
        frames: List<java.io.File>,
        audioFile: java.io.File?,
        teacherId: String,
        teacherName: String,
        subject: String,
        durationMs: Long,
        fileSizeBytes: Long
    ): Result<com.edge.smartboard.models.TeacherUploadResponse> {
        return try {
            val token = "Bearer ${getToken()}"

            // Video part
            val videoBody = videoFile.asRequestBody("video/mp4".toMediaTypeOrNull())
            val videoPart = MultipartBody.Part.createFormData("video", videoFile.name, videoBody)

            // Frame parts (each named "frames")
            val frameParts = frames.map { f ->
                val fb = f.asRequestBody("image/jpeg".toMediaTypeOrNull())
                MultipartBody.Part.createFormData("frames", f.name, fb)
            }

            // Audio part (optional)
            val audioPart = audioFile?.let { af ->
                val ab = af.asRequestBody("audio/wav".toMediaTypeOrNull())
                MultipartBody.Part.createFormData("audio", af.name, ab)
            }

            val response = api.uploadTeacherSession(
                token         = token,
                video         = videoPart,
                frames        = frameParts,
                audio         = audioPart,
                teacherId     = teacherId.toRequestBody("text/plain".toMediaTypeOrNull()),
                teacherName   = teacherName.toRequestBody("text/plain".toMediaTypeOrNull()),
                subject       = subject.toRequestBody("text/plain".toMediaTypeOrNull()),
                durationMs    = durationMs.toString().toRequestBody("text/plain".toMediaTypeOrNull()),
                frameCount    = frames.size.toString().toRequestBody("text/plain".toMediaTypeOrNull()),
                fileSizeBytes = fileSizeBytes.toString().toRequestBody("text/plain".toMediaTypeOrNull())
            )
            if (response.isSuccessful) Result.success(response.body()!!)
            else Result.failure(Exception("Upload failed: ${response.code()} ${response.message()}"))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }
}
