package com.edge.smartboard.worker

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.ServiceInfo
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.hilt.work.HiltWorker
import androidx.work.*
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import java.util.concurrent.TimeUnit
import java.io.File
import com.edge.smartboard.repository.EdgeRepository

/**
 * WorkManager worker for background ZIP upload with auto-resume.
 */
@HiltWorker
class UploadWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted workerParams: WorkerParameters,
    private val repository: EdgeRepository
) : CoroutineWorker(context, workerParams) {

    companion object {
        const val KEY_SESSION_ID  = "session_id"
        const val KEY_FILE_PATH   = "file_path"
        const val CHANNEL_ID      = "upload_worker_channel"
        const val NOTIF_ID        = 2001
        const val KEY_ERROR       = "error"
        const val KEY_METADATA    = "metadata"
        const val KEY_SERVER_SID  = "server_session_id"
        private const val TAG     = "UploadWorker"
        private const val MAX_ATTEMPTS = 5

        /** The id used for the upload of a capture zip; the capture screen uses it to follow the upload. */
        fun sessionIdFor(zipPath: String): String =
            "SID-" + File(zipPath).nameWithoutExtension.removePrefix("capture_")

        fun uniqueName(sessionId: String) = "upload_$sessionId"

        fun enqueue(context: Context, sessionId: String, filePath: String, metadataJson: String? = null): Operation {
            val wifiOnly = context.getSharedPreferences(
                com.edge.smartboard.ui.capture.ScreenCaptureService.PREFS, Context.MODE_PRIVATE
            ).getBoolean(com.edge.smartboard.ui.capture.ScreenCaptureService.PREF_WIFI_ONLY, false)
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(if (wifiOnly) NetworkType.UNMETERED else NetworkType.CONNECTED)
                .setRequiresBatteryNotLow(false)
                .build()

            val data = workDataOf(
                KEY_SESSION_ID to sessionId,
                KEY_FILE_PATH  to filePath,
                KEY_METADATA   to metadataJson
            )

            val request = OneTimeWorkRequestBuilder<UploadWorker>()
                .setInputData(data)
                .setConstraints(constraints)
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                .addTag(uniqueName(sessionId))
                .build()

            // KEEP: a second request for the same recording must not restart an upload in progress.
            return WorkManager.getInstance(context)
                .enqueueUniqueWork(uniqueName(sessionId), ExistingWorkPolicy.KEEP, request)
        }
    }

    override suspend fun doWork(): androidx.work.ListenableWorker.Result {
        val sessionId = inputData.getString(KEY_SESSION_ID) ?: return androidx.work.ListenableWorker.Result.failure()
        val filePath  = inputData.getString(KEY_FILE_PATH)  ?: return androidx.work.ListenableWorker.Result.failure()

        val zipFile = File(filePath)
        if (!zipFile.exists()) {
            Log.e(TAG, "$sessionId: $filePath does not exist")
            return androidx.work.ListenableWorker.Result.failure(workDataOf(KEY_ERROR to "Recording file is missing"))
        }

        createNotificationChannel()
        showProgress(sessionId, 0)

        return try {
            // Teacher, subject, topic, duration... entered before recording (see LectureInfo)
            val metadataJson = inputData.getString(KEY_METADATA)
                ?: """{"source": "edge_smartboard", "timestamp": "${System.currentTimeMillis()}"}"""

            Log.d(TAG, "$sessionId: uploading ${zipFile.length()} bytes (attempt ${runAttemptCount + 1})")
            val uploadResult = repository.uploadSession(zipFile, sessionId, metadataJson)

            if (uploadResult.isSuccess) {
                showProgress(sessionId, 100)
                Log.d(TAG, "$sessionId: upload accepted by the server")

                // Storage Cleanup
                zipFile.delete()
                val dir = File(zipFile.absolutePath.removeSuffix(".zip"))
                if (dir.exists()) {
                    dir.deleteRecursively()
                }

                val serverSid = uploadResult.getOrNull()?.sessionId ?: sessionId
                androidx.work.ListenableWorker.Result.success(workDataOf(KEY_SERVER_SID to serverSid))
            } else {
                throw Exception(uploadResult.exceptionOrNull()?.message ?: "Upload failed")
            }
        } catch (e: Exception) {
            Log.w(TAG, "$sessionId: upload failed: ${e.message}")
            if (runAttemptCount + 1 < MAX_ATTEMPTS) androidx.work.ListenableWorker.Result.retry()
            else androidx.work.ListenableWorker.Result.failure(workDataOf(KEY_ERROR to (e.message ?: "Upload failed")))
        }
    }

    /**
     * Shows the upload notification. Running as a foreground service is only a bonus (it keeps a long
     * upload alive): Android can refuse it (app in the background on Android 12+, missing type on 14+),
     * and that must never stop the upload itself, so any error here is only logged.
     */
    private suspend fun showProgress(sessionId: String, progress: Int) {
        try {
            setForeground(createForegroundInfo(sessionId, progress))
        } catch (e: Exception) {
            Log.w(TAG, "Upload continues without a foreground notification: ${e.message}")
        }
    }

    private fun createForegroundInfo(sessionId: String, progress: Int): ForegroundInfo {
        val notification = NotificationCompat.Builder(applicationContext, CHANNEL_ID)
            .setContentTitle("Uploading Session")
            .setContentText("$sessionId — $progress%")
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setProgress(100, progress, progress == 0)
            .setOngoing(true)
            .build()
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ForegroundInfo(NOTIF_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            ForegroundInfo(NOTIF_ID, notification)
        }
    }

    private fun createNotificationChannel() {
        val channel = NotificationChannel(
            CHANNEL_ID, "Upload Service", NotificationManager.IMPORTANCE_LOW
        )
        val manager = applicationContext.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(channel)
    }
}
