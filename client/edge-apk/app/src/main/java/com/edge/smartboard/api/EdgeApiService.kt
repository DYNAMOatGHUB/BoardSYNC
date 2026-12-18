package com.edge.smartboard.api

import com.edge.smartboard.models.*
import okhttp3.MultipartBody
import okhttp3.RequestBody
import retrofit2.Response
import retrofit2.http.*

interface EdgeApiService {

    @POST("/api/v1/auth/login")
    suspend fun login(
        @Body request: LoginRequest
    ): Response<LoginResponse>

    @Multipart
    @POST("/api/v1/sessions/upload")
    suspend fun uploadSession(
        @Header("Authorization") token: String,
        @Part zip: MultipartBody.Part,
        @Part("session_id") sessionId: RequestBody,
        @Part("metadata") metadata: RequestBody
    ): Response<UploadResponse>

    @GET("/api/v1/catalog")
    suspend fun getCatalog(@Header("Authorization") token: String): Response<AppCatalog>

    @POST("/api/v1/auth/logout")
    suspend fun logout(@Header("Authorization") token: String): Response<SimpleResponse>

    @GET("/api/v1/auth/me")
    suspend fun me(@Header("Authorization") token: String): Response<UserInfo>

    @POST("/api/v1/auth/change-password")
    suspend fun changePassword(
        @Header("Authorization") token: String,
        @Body body: ChangePasswordRequest
    ): Response<SimpleResponse>

    @GET("/api/v1/users")
    suspend fun listUsers(@Header("Authorization") token: String): Response<List<UserInfo>>

    @POST("/api/v1/users")
    suspend fun createUser(
        @Header("Authorization") token: String,
        @Body body: CreateUserRequest
    ): Response<UserInfo>

    @DELETE("/api/v1/users/{email}")
    suspend fun deleteUser(
        @Header("Authorization") token: String,
        @Path("email") email: String
    ): Response<SimpleResponse>

    @GET("session/{id}/evaluation")
    suspend fun getEvaluation(
        @Header("Authorization") token: String,
        @Path("id") sessionId: String
    ): Response<SessionEvaluation>

    @POST("session/{id}/reprocess")
    suspend fun reprocessSession(
        @Header("Authorization") token: String,
        @Path("id") sessionId: String
    ): Response<SimpleResponse>

    @GET("teachers")
    suspend fun getTeachers(@Header("Authorization") token: String): Response<List<TeacherSummary>>

    @GET("notifications")
    suspend fun getNotifications(@Header("Authorization") token: String): Response<List<AppNotification>>

    @POST("notifications/read")
    suspend fun markNotificationsRead(@Header("Authorization") token: String): Response<SimpleResponse>

    @GET("session")
    suspend fun getSessions(
        @Header("Authorization") token: String
    ): Response<List<Session>>

    @GET("session/{id}")
    suspend fun getSession(
        @Header("Authorization") token: String,
        @Path("id") sessionId: String
    ): Response<Session>

    @GET("reports")
    suspend fun getReports(
        @Header("Authorization") token: String
    ): Response<List<Report>>

    @GET("reports/{sessionId}")
    suspend fun getReport(
        @Header("Authorization") token: String,
        @Path("sessionId") sessionId: String
    ): Response<Report>

    @GET("status")
    suspend fun getStatus(
        @Header("Authorization") token: String
    ): Response<SystemMetrics>

    @GET("dashboard")
    suspend fun getDashboard(
        @Header("Authorization") token: String
    ): Response<AdminDashboard>

    @GET("history")
    suspend fun getHistory(
        @Header("Authorization") token: String,
        @Query("page") page: Int = 0,
        @Query("limit") limit: Int = 20
    ): Response<List<HistoryItem>>

    @GET("live/{sessionId}")
    suspend fun getLiveFrame(
        @Header("Authorization") token: String,
        @Path("sessionId") sessionId: String
    ): Response<LiveFrame>

    // Teacher Analysis Upload — video + frames + audio in one multipart request
    @Multipart
    @POST("teacher/upload")
    suspend fun uploadTeacherSession(
        @Header("Authorization")        token: String,
        @Part                           video: MultipartBody.Part,
        @Part                           frames: List<MultipartBody.Part>,
        @Part                           audio: MultipartBody.Part?,
        @Part("teacher_id")             teacherId: RequestBody,
        @Part("teacher_name")           teacherName: RequestBody,
        @Part("subject")                subject: RequestBody,
        @Part("duration_ms")            durationMs: RequestBody,
        @Part("frame_count")            frameCount: RequestBody,
        @Part("file_size_bytes")        fileSizeBytes: RequestBody
    ): Response<TeacherUploadResponse>
}
