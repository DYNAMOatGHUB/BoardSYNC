package com.edge.smartboard.ui.capture

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.ImageReader
import android.media.MediaRecorder
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.IBinder
import android.util.DisplayMetrics
import android.util.Log
import android.view.WindowManager
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationCompat
import com.edge.smartboard.worker.UploadWorker
import kotlinx.coroutines.*
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class ScreenCaptureService : Service() {

    companion object {
        const val CHANNEL_ID  = "screen_capture_channel"
        const val NOTIF_ID    = 1001
        const val ACTION_STOP = "com.edge.smartboard.STOP_CAPTURE"
        /** Extra: JSON with teacherName, subject, topic, classRoom, department (see LectureInfo). */
        const val EXTRA_METADATA = "metadata"
        /** Capture quality chosen in Settings: "720p", "1080p" or "Native". */
        const val PREFS = "capture_prefs"
        const val PREF_QUALITY = "capture_quality"
        /** Frames checked per second (1-5); only changed frames are kept. */
        const val PREF_FPS = "capture_fps"
        /** Upload recordings only on Wi-Fi / unmetered networks. */
        const val PREF_WIFI_ONLY = "upload_wifi_only"
        private const val TAG = "ScreenCapSvc"
        /** Save a frame at least this often, even when the screen did not change. */
        private const val KEYFRAME_MS = 10_000L
        /** Save a frame when at least this share of the screen changed (0.4 %). */
        private const val CHANGE_FRACTION = 0.004

        @Volatile var savedFilePath: String? = null
        @Volatile var durationSeconds: Long  = 0L
        @Volatile var fileSizeBytes: Long    = 0L
        @Volatile var isRunning: Boolean     = false
        /** Set when stopping could not produce a zip, so the screen stops waiting for one. */
        @Volatile var lastError: String?     = null
    }

    private var mediaProjection: MediaProjection? = null
    private var virtualDisplay: VirtualDisplay?   = null
    private var imageReader: ImageReader?         = null
    private var audioRecord: AudioRecord?         = null
    
    private val serviceScope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private var isStopping = false
    
    private var outputDir: File? = null
    private var audioFile: File? = null
    private var zipFile: File? = null
    
    private var startTimeMs = 0L
    private var frameCount = 0
    private var lastMat: Mat? = null
    /** Latest screen image (kept because the display only sends a new image when something changes). */
    private var currentMat: Mat? = null
    private var lastSavedMs = 0L
    private var audioJob: Job? = null
    private var metadataJson: String = "{}"
    private var frameJob: Job? = null

    override fun onCreate() {
        super.onCreate()
        if (!OpenCVLoader.initDebug()) {
            Log.e(TAG, "OpenCV initialization failed!")
        } else {
            Log.d(TAG, "OpenCV initialization succeeded!")
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopCaptureAndSelf()
            return START_NOT_STICKY
        }

        val resultCode = intent?.getIntExtra("resultCode", 0) ?: 0
        @Suppress("DEPRECATION")
        val data: Intent? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            intent?.getParcelableExtra("data", Intent::class.java)
        } else {
            intent?.getParcelableExtra("data")
        }

        if (resultCode == 0 || data == null) {
            stopSelf()
            return START_NOT_STICKY
        }

        metadataJson = intent?.getStringExtra(EXTRA_METADATA) ?: "{}"

        createNotificationChannel()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            // Android 14+ silences the microphone for a background app unless the service is
            // also a "microphone" foreground service, so add that type when audio is allowed.
            var type = ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R && hasAudioPermission()) {
                type = type or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            }
            startForeground(NOTIF_ID, buildNotification("Starting capture..."), type)
        } else {
            startForeground(NOTIF_ID, buildNotification("Starting capture..."))
        }

        val wm = getSystemService(WINDOW_SERVICE) as WindowManager
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        wm.defaultDisplay.getRealMetrics(metrics)
        
        val projManager = getSystemService(MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        mediaProjection = projManager.getMediaProjection(resultCode, data)
        mediaProjection?.registerCallback(object : MediaProjection.Callback() {
            override fun onStop() { stopCaptureAndSelf() }
        }, null)

        val dir = File(getExternalFilesDir(null), "capture_${System.currentTimeMillis()}")
        dir.mkdirs()
        outputDir = dir
        audioFile = File(dir, "audio.pcm")
        zipFile = File(getExternalFilesDir(null), "${dir.name}.zip")

        // Capture size from Settings: the screen's shorter side is scaled to 720 or 1080 pixels
        // (never above the real screen), or the native resolution. Sizes are kept even.
        val quality = getSharedPreferences(PREFS, MODE_PRIVATE).getString(PREF_QUALITY, "1080p") ?: "1080p"
        val shortSide = minOf(metrics.widthPixels, metrics.heightPixels).coerceAtLeast(1)
        val targetShort = when (quality) {
            "720p"  -> 720
            "1080p" -> 1080
            else    -> shortSide
        }.coerceAtMost(shortSide)
        val scale = targetShort.toFloat() / shortSide
        val captureWidth  = ((metrics.widthPixels * scale).toInt() / 2 * 2).coerceAtLeast(2)
        val captureHeight = ((metrics.heightPixels * scale).toInt() / 2 * 2).coerceAtLeast(2)

        imageReader = ImageReader.newInstance(captureWidth, captureHeight, PixelFormat.RGBA_8888, 3)
        virtualDisplay = mediaProjection?.createVirtualDisplay(
            "EdgeCapture", captureWidth, captureHeight, metrics.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, imageReader?.surface, null, null
        )

        startTimeMs = System.currentTimeMillis()
        isRunning = true

        startAudioRecording()
        startFrameCapture(dir)
        startNotificationUpdates()

        return START_STICKY
    }

    private fun startAudioRecording() {
        if (!hasAudioPermission()) {
            Log.e(TAG, "Audio permission not granted: recording frames only")
            return
        }
        val sampleRate = 16000
        val channelConfig = AudioFormat.CHANNEL_IN_MONO
        val audioFormat = AudioFormat.ENCODING_PCM_16BIT
        val minBufferSize = AudioRecord.getMinBufferSize(sampleRate, channelConfig, audioFormat)

        try {
            audioRecord = AudioRecord(MediaRecorder.AudioSource.MIC, sampleRate, channelConfig, audioFormat, minBufferSize)
            audioRecord?.startRecording()
        } catch (e: Exception) {
            Log.e(TAG, "Microphone could not start: recording frames only", e)
            audioRecord?.release()
            audioRecord = null
            return
        }

        audioJob = serviceScope.launch {
            FileOutputStream(audioFile).use { fos ->
                val buffer = ByteArray(minBufferSize)
                while (isActive && isRunning) {
                    val read = audioRecord?.read(buffer, 0, buffer.size) ?: 0
                    if (read > 0) fos.write(buffer, 0, read)
                }
            }
        }
    }

    private fun hasAudioPermission() =
        ActivityCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun startFrameCapture(dir: File) {
        val fps = getSharedPreferences(PREFS, MODE_PRIVATE).getInt(PREF_FPS, 1).coerceIn(1, 5)
        val intervalMs = 1000L / fps
        frameJob = serviceScope.launch {
            while (isActive && isRunning) {
                delay(intervalMs) // frame rate from Settings (default 1 per second)
                captureFrame(dir)
            }
        }
    }

    /**
     * Called every tick (1-5 per second). Saves a frame when the screen changed noticeably since the
     * last saved frame, and in any case every KEYFRAME_MS, so even a static board leaves a timeline.
     * The virtual display only delivers a new image when the screen changes, so the latest image is
     * kept in [currentMat] and reused for keyframes.
     */
    private fun captureFrame(dir: File) {
        val image = imageReader?.acquireLatestImage()
        if (image != null) {
            try {
                val plane = image.planes[0]
                val rowPadding = plane.rowStride - plane.pixelStride * image.width
                val bmp = Bitmap.createBitmap(image.width + rowPadding / plane.pixelStride, image.height, Bitmap.Config.ARGB_8888)
                bmp.copyPixelsFromBuffer(plane.buffer)
                val cropped = Bitmap.createBitmap(bmp, 0, 0, image.width, image.height)
                bmp.recycle()
                val mat = Mat()
                Utils.bitmapToMat(cropped, mat)          // RGBA
                cropped.recycle()
                currentMat?.release()
                currentMat = mat
            } catch (e: Exception) {
                Log.w(TAG, "Frame read error: ${e.message}")
            } finally {
                image.close()
            }
        }
        val cur = currentMat ?: return
        try {
            val now = System.currentTimeMillis()
            val last = lastMat
            val changed = last == null || changedFraction(last, cur) >= CHANGE_FRACTION
            val keyframe = now - lastSavedMs >= KEYFRAME_MS
            if (!changed && !keyframe) return

            val file = File(dir, "frame_%05d.jpg".format(frameCount++))
            val saveBmp = Bitmap.createBitmap(cur.cols(), cur.rows(), Bitmap.Config.ARGB_8888)
            Utils.matToBitmap(cur, saveBmp)
            FileOutputStream(file).use { saveBmp.compress(Bitmap.CompressFormat.JPEG, 80, it) }
            saveBmp.recycle()
            lastMat?.release()
            lastMat = cur.clone()
            lastSavedMs = now
        } catch (e: Exception) {
            Log.w(TAG, "Frame save error: ${e.message}")
        }
    }

    /**
     * Share of pixels that changed visibly between two frames (0.0-1.0), measured on a small
     * greyscale copy so it is cheap. A few handwritten words on a 1080p board is about 0.3-1 %;
     * a ticking clock is well below 0.1 %.
     */
    private fun changedFraction(a: Mat, b: Mat): Double {
        val small = Size(320.0, 180.0)
        val ga = Mat(); val gb = Mat(); val diff = Mat()
        try {
            Imgproc.cvtColor(a, ga, Imgproc.COLOR_RGBA2GRAY)
            Imgproc.cvtColor(b, gb, Imgproc.COLOR_RGBA2GRAY)
            Imgproc.resize(ga, ga, small, 0.0, 0.0, Imgproc.INTER_AREA)
            Imgproc.resize(gb, gb, small, 0.0, 0.0, Imgproc.INTER_AREA)
            Core.absdiff(ga, gb, diff)
            Imgproc.threshold(diff, diff, 25.0, 255.0, Imgproc.THRESH_BINARY)
            return Core.countNonZero(diff).toDouble() / diff.total().toDouble()
        } finally {
            ga.release(); gb.release(); diff.release()
        }
    }

    private fun startNotificationUpdates() {
        serviceScope.launch {
            while (isActive && isRunning) {
                delay(1000L)
                durationSeconds = (System.currentTimeMillis() - startTimeMs) / 1000L
                updateNotification("● REC  %02d:%02d:%02d".format(durationSeconds / 3600, (durationSeconds % 3600) / 60, durationSeconds % 60))
            }
        }
    }

    private fun stopCaptureAndSelf() {
        if (isStopping) return
        isStopping = true
        isRunning = false
        updateNotification("Saving recording...")

        serviceScope.launch {
            try {
                // Let the frame and audio loops finish first, so nothing is still using the
                // image reader, the last frame or the audio file when they are released.
                frameJob?.cancelAndJoin()
                // Keep the board as it looked at the end, unless a frame was saved moments ago.
                if (System.currentTimeMillis() - lastSavedMs > 5_000L) {
                    outputDir?.let { lastSavedMs = 0L; captureFrame(it) }
                }
                withTimeoutOrNull(5_000L) { audioJob?.join() }

                try { audioRecord?.stop() } catch (e: Exception) { Log.w(TAG, "audio stop: ${e.message}") }
                audioRecord?.release()
                audioRecord = null
                virtualDisplay?.release()
                try { mediaProjection?.stop() } catch (e: Exception) { Log.w(TAG, "projection stop: ${e.message}") }
                imageReader?.close()
                lastMat?.release()
                lastMat = null
                currentMat?.release()
                currentMat = null

                // PCM -> WAV (only when the microphone actually recorded something)
                audioFile?.let { pcm ->
                    if (pcm.exists() && pcm.length() > 0) {
                        pcmToWav(pcm, File(outputDir, "audio.wav"), 16000, 1, 16)
                    }
                    pcm.delete()
                }

                val files = outputDir?.listFiles()?.filter { it.isFile }.orEmpty()
                if (files.isEmpty()) {
                    Log.e(TAG, "Nothing was captured (no frames, no audio): no upload")
                    lastError = "Nothing was captured (no screen frames and no audio)."
                    return@launch
                }

                zipFile?.let { zip ->
                    ZipOutputStream(FileOutputStream(zip)).use { zos ->
                        files.forEach { file ->
                            zos.putNextEntry(ZipEntry(file.name))
                            FileInputStream(file).use { it.copyTo(zos) }
                            zos.closeEntry()
                        }
                    }
                    Log.d(TAG, "Saved ${files.size} files to ${zip.absolutePath} (${zip.length()} bytes)")

                    // Queue the upload here, in the service, so it happens even when the app
                    // screen is closed or the recording was stopped from the notification.
                    UploadWorker.enqueue(
                        applicationContext,
                        UploadWorker.sessionIdFor(zip.absolutePath),
                        zip.absolutePath,
                        uploadMetadata(hasAudio = files.any { it.name == "audio.wav" }, frames = files.count { it.name.endsWith(".jpg") })
                    )
                }

                fileSizeBytes = zipFile?.length() ?: 0L
                savedFilePath = zipFile?.absolutePath
            } catch (e: Exception) {
                Log.e(TAG, "Saving the recording failed", e)
                lastError = "Saving the recording failed: ${e.message}"
            } finally {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
            }
        }
    }

    /** The lecture details plus what was captured, as the JSON the server reads from the upload. */
    private fun uploadMetadata(hasAudio: Boolean, frames: Int): String {
        val json = try { org.json.JSONObject(metadataJson) } catch (e: Exception) { org.json.JSONObject() }
        json.put("source", "edge_smartboard")
        json.put("durationSeconds", (System.currentTimeMillis() - startTimeMs) / 1000L)
        json.put("frames", frames)
        json.put("hasAudio", hasAudio)
        json.put("timestamp", System.currentTimeMillis())
        return json.toString()
    }

    private fun pcmToWav(pcmFile: File, wavFile: File, sampleRate: Int, channels: Int, bits: Int) {
        val pcmSize = pcmFile.length()
        val wavSize = pcmSize + 36
        val byteRate = sampleRate * channels * bits / 8
        
        val header = ByteArray(44)
        header[0] = 'R'.code.toByte(); header[1] = 'I'.code.toByte(); header[2] = 'F'.code.toByte(); header[3] = 'F'.code.toByte()
        header[4] = (wavSize and 0xff).toByte(); header[5] = ((wavSize shr 8) and 0xff).toByte(); header[6] = ((wavSize shr 16) and 0xff).toByte(); header[7] = ((wavSize shr 24) and 0xff).toByte()
        header[8] = 'W'.code.toByte(); header[9] = 'A'.code.toByte(); header[10] = 'V'.code.toByte(); header[11] = 'E'.code.toByte()
        header[12] = 'f'.code.toByte(); header[13] = 'm'.code.toByte(); header[14] = 't'.code.toByte(); header[15] = ' '.code.toByte()
        header[16] = 16; header[17] = 0; header[18] = 0; header[19] = 0
        header[20] = 1; header[21] = 0
        header[22] = channels.toByte(); header[23] = 0
        header[24] = (sampleRate and 0xff).toByte(); header[25] = ((sampleRate shr 8) and 0xff).toByte(); header[26] = ((sampleRate shr 16) and 0xff).toByte(); header[27] = ((sampleRate shr 24) and 0xff).toByte()
        header[28] = (byteRate and 0xff).toByte(); header[29] = ((byteRate shr 8) and 0xff).toByte(); header[30] = ((byteRate shr 16) and 0xff).toByte(); header[31] = ((byteRate shr 24) and 0xff).toByte()
        header[32] = (channels * bits / 8).toByte(); header[33] = 0
        header[34] = bits.toByte(); header[35] = 0
        header[36] = 'd'.code.toByte(); header[37] = 'a'.code.toByte(); header[38] = 't'.code.toByte(); header[39] = 'a'.code.toByte()
        header[40] = (pcmSize and 0xff).toByte(); header[41] = ((pcmSize shr 8) and 0xff).toByte(); header[42] = ((pcmSize shr 16) and 0xff).toByte(); header[43] = ((pcmSize shr 24) and 0xff).toByte()
        
        FileOutputStream(wavFile).use { out ->
            out.write(header)
            FileInputStream(pcmFile).use { input -> input.copyTo(out) }
        }
    }

    private fun buildNotification(text: String): Notification {
        val stopIntent = PendingIntent.getService(this, 0, Intent(this, ScreenCaptureService::class.java).apply { action = ACTION_STOP }, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("BoardSync Screen Capture")
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_menu_camera)
            .setOngoing(true)
            .addAction(android.R.drawable.ic_media_pause, "Stop & Save", stopIntent)
            .build()
    }
    
    private fun updateNotification(text: String) = getSystemService(NotificationManager::class.java).notify(NOTIF_ID, buildNotification(text))
    private fun createNotificationChannel() {
        getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(CHANNEL_ID, "Screen Capture", NotificationManager.IMPORTANCE_LOW))
    }
    
    override fun onDestroy() {
        serviceScope.cancel()
        super.onDestroy()
    }
    override fun onBind(intent: Intent?): IBinder? = null
}
