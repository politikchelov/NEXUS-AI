package ai.nexus.agent

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.BatteryManager
import android.os.Build
import android.os.IBinder
import android.os.VibrationEffect
import android.os.Vibrator
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class DeviceAgentService : Service() {
    private val worker = Executors.newSingleThreadScheduledExecutor()
    @Volatile private var configured = false
    private lateinit var server: String
    private lateinit var agentId: String
    private lateinit var token: String

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val saved = getSharedPreferences("nexus-agent", MODE_PRIVATE)
        val serverValue = intent?.getStringExtra("server") ?: saved.getString("server", null)
        val idValue = intent?.getStringExtra("agent_id") ?: saved.getString("agent_id", null)
        val tokenValue = intent?.getStringExtra("token") ?: saved.getString("token", null)
        if (!serverValue.isNullOrBlank() && !idValue.isNullOrBlank() && !tokenValue.isNullOrBlank()) {
            server = serverValue
            agentId = idValue
            token = tokenValue
        }
        if (!configured && ::server.isInitialized && ::agentId.isInitialized && ::token.isInitialized) {
            configured = true
            startForeground(29, notification())
            worker.scheduleWithFixedDelay({ pollTasks() }, 0, 2, TimeUnit.SECONDS)
        }
        return START_STICKY
    }

    private fun pollTasks() {
        try {
            val tasks = ApiClient.array(server, "/api/agents/$agentId/tasks", token)
            for (index in 0 until tasks.length()) {
                val task = tasks.getJSONObject(index)
                val taskId = task.getString("id")
                val report = try {
                    JSONObject().put("result", execute(task.getString("action")))
                } catch (error: Exception) {
                    JSONObject().put("result", JSONObject()).put("error", (error.message ?: "Device action failed").take(500))
                }
                ApiClient.request(server, "/api/agents/$agentId/tasks/$taskId/result", "POST", token, report)
            }
        } catch (error: Exception) {
            val retryNotification = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                Notification.Builder(this, "nexus-agent")
                    .setContentTitle("NEXUS Agent · нет соединения")
                    .setContentText(error.message?.take(100) ?: "Повторная попытка через несколько секунд")
                    .setSmallIcon(android.R.drawable.stat_notify_sync)
                    .setOngoing(true)
                    .build()
            } else {
                @Suppress("DEPRECATION")
                Notification.Builder(this)
                    .setContentTitle("NEXUS Agent · нет соединения")
                    .setContentText(error.message?.take(100) ?: "Повторная попытка через несколько секунд")
                    .setSmallIcon(android.R.drawable.stat_notify_sync)
                    .setOngoing(true)
                    .build()
            }
            getSystemService(NotificationManager::class.java).notify(29, retryNotification)
        }
    }

    private fun execute(action: String): JSONObject {
        return when (action) {
            "battery_status" -> {
                val batteryManager = getSystemService(BATTERY_SERVICE) as BatteryManager
                val batteryIntent = registerReceiver(null, android.content.IntentFilter(android.content.Intent.ACTION_BATTERY_CHANGED))
                val level = batteryIntent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
                val scale = batteryIntent?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
                val status = batteryIntent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
                JSONObject()
                    .put("level_percent", if (level >= 0 && scale > 0) level * 100 / scale else batteryManager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY))
                    .put("charging", status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL)
                }
            "vibrate" -> {
                val duration = 250L
                val vibrator = getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) vibrator.vibrate(VibrationEffect.createOneShot(duration, VibrationEffect.DEFAULT_AMPLITUDE))
                else vibrateLegacy(vibrator, duration)
                JSONObject().put("vibrated_ms", duration)
            }
            else -> throw IllegalArgumentException("Unsupported Android action")
        }

        @Suppress("DEPRECATION")
        private fun vibrateLegacy(vibrator: Vibrator, duration: Long) {
            vibrator.vibrate(duration)
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel("nexus-agent", "NEXUS device agent", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun notification(): Notification {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, "nexus-agent")
                .setContentTitle("NEXUS Agent активен")
                .setContentText("Ожидает только подтверждённые вами команды")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setOngoing(true)
                .build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
                .setContentTitle("NEXUS Agent активен")
                .setContentText("Ожидает только подтверждённые вами команды")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setOngoing(true)
                .build()
        }
    }

    override fun onDestroy() {
        configured = false
        worker.shutdownNow()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
