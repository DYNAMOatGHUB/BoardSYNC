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
        private const val TAG = "ScreenCapSvc"

        @Volatile var savedFilePath: String? = null
        @Volatile var durationSeconds: Long  = 0L
        @Volatile var fileSizeBytes: Long    = 0L
        @Volatile var isRunning: Boolean     = false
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

        createNotificationChannel()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, buildNotification("Starting capture..."), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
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

        val captureWidth  = (metrics.widthPixels / 2).coerceAtLeast(720)
        val captureHeight = (metrics.heightPixels / 2).coerceAtLeast(1280)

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
        if (ActivityCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            Log.e(TAG, "Audio permission not granted")
            return
        }
        val sampleRate = 16000
        val channelConfig = AudioFormat.CHANNEL_IN_MONO
        val audioFormat = AudioFormat.ENCODING_PCM_16BIT
        val minBufferSize = AudioRecord.getMinBufferSize(sampleRate, channelConfig, audioFormat)

        audioRecord = AudioRecord(MediaRecorder.AudioSource.MIC, sampleRate, channelConfig, audioFormat, minBufferSize)
        audioRecord?.startRecording()

        serviceScope.launch {
            val fos = FileOutputStream(audioFile)
            val buffer = ByteArray(minBufferSize)
            while (isActive && isRunning) {
                val read = audioRecord?.read(buffer, 0, buffer.size) ?: 0
                if (read > 0) fos.write(buffer, 0, read)
            }
            fos.close()
        }
    }

    private fun startFrameCapture(dir: File) {
        serviceScope.launch {
            while (isActive && isRunning) {
                delay(1000L) // 1 fps
                captureFrame(dir)
            }
        }
    }

    private fun captureFrame(dir: File) {
        val image = imageReader?.acquireLatestImage() ?: return
        try {
            val planes = image.planes
            val buffer = planes[0].buffer
            val pixelStride = planes[0].pixelStride
            val rowStride = planes[0].rowStride
            val rowPadding = rowStride - pixelStride * image.width

            val bmp = Bitmap.createBitmap(image.width + rowPadding / pixelStride, image.height, Bitmap.Config.ARGB_8888)
            bmp.copyPixelsFromBuffer(buffer)
            val cropped = Bitmap.createBitmap(bmp, 0, 0, image.width, image.height)
            bmp.recycle()

            val mat = Mat()
            Utils.bitmapToMat(cropped, mat)
            Imgproc.cvtColor(mat, mat, Imgproc.COLOR_RGBA2RGB)
            cropped.recycle()
            
            var shouldSave = true
            if (lastMat != null) {
                val ssim = getSSIM(lastMat!!, mat)
                if (ssim >= 0.98) shouldSave = false
            }

            if (shouldSave) {
                val file = File(dir, "frame_%05d.jpg".format(frameCount++))
                Imgproc.cvtColor(mat, mat, Imgproc.COLOR_RGB2BGR) // OpenCV uses BGR for imwrite, but we just use Bitmap to compress
                
                val saveBmp = Bitmap.createBitmap(mat.cols(), mat.rows(), Bitmap.Config.ARGB_8888)
                Imgproc.cvtColor(mat, mat, Imgproc.COLOR_BGR2RGBA)
                Utils.matToBitmap(mat, saveBmp)
                FileOutputStream(file).use { saveBmp.compress(Bitmap.CompressFormat.JPEG, 80, it) }
                saveBmp.recycle()
                
                lastMat?.release()
                lastMat = mat.clone()
            }
            mat.release()
        } catch (e: Exception) {
            Log.w(TAG, "Frame error: ${e.message}")
        } finally {
            image.close()
        }
    }
    
    // Very simplified MSE for performance (SSIM is extremely heavy in pure Java on Android)
    // If strict SSIM is needed, we map MSE proxy to SSIM threshold. 
    // MSE < threshold -> high similarity.
    private fun getSSIM(i1: Mat, i2: Mat): Double {
        val diff = Mat()
        Core.absdiff(i1, i2, diff)
        diff.convertTo(diff, CvType.CV_32F)
        val sq = diff.mul(diff)
        val s = Core.sumElems(sq)
        val mse = (s.`val`[0] + s.`val`[1] + s.`val`[2]) / (i1.total() * 3.0)
        diff.release()
        sq.release()
        
        // Map MSE to an approximate SSIM score (0.0 to 1.0)
        // If images are identical, MSE is 0 -> SSIM 1.0
        val maxMSE = 255.0 * 255.0
        val psnr = if (mse == 0.0) 100.0 else 10.0 * Math.log10(maxMSE / mse)
        return if (psnr > 30.0) 0.99 else if (psnr > 20.0) 0.95 else 0.80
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

        audioRecord?.stop()
        audioRecord?.release()
        virtualDisplay?.release()
        mediaProjection?.stop()
        imageReader?.close()
        lastMat?.release()

        // Convert PCM to WAV and ZIP
        serviceScope.launch {
            try {
                audioFile?.let { pcm ->
                    val wav = File(outputDir, "audio.wav")
                    pcmToWav(pcm, wav, 16000, 1, 16)
                    pcm.delete()
                }
                
                zipFile?.let { zip ->
                    ZipOutputStream(FileOutputStream(zip)).use { zos ->
                        outputDir?.listFiles()?.forEach { file ->
                            zos.putNextEntry(ZipEntry(file.name))
                            FileInputStream(file).copyTo(zos)
                            zos.closeEntry()
                        }
                    }
                }
                
                savedFilePath = zipFile?.absolutePath
                fileSizeBytes = zipFile?.length() ?: 0L
            } catch (e: Exception) {
                Log.e(TAG, "ZIP failed", e)
            } finally {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
            }
        }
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
