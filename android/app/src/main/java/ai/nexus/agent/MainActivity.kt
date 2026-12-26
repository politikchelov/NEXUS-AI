package ai.nexus.agent

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val worker = Executors.newSingleThreadExecutor()
    private lateinit var serverInput: EditText
    private lateinit var codeInput: EditText
    private lateinit var stateLabel: TextView
    private val preferences by lazy { getSharedPreferences("nexus-agent", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = android.graphics.Color.rgb(9, 14, 22)
        window.navigationBarColor = android.graphics.Color.rgb(9, 14, 22)
        window.decorView.systemUiVisibility = 0
        val background = android.graphics.Color.rgb(9, 14, 22)
        val cyan = android.graphics.Color.rgb(89, 223, 208)
        val white = android.graphics.Color.rgb(234, 240, 246)
        val muted = android.graphics.Color.rgb(137, 152, 167)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(24.dp(), 28.dp(), 24.dp(), 24.dp())
            setBackgroundColor(background)
        }
        root.addView(TextView(this).apply {
            text = "NEXUS / AGENT"
            textSize = 12f
            letterSpacing = .16f
            setTextColor(cyan)
        })
        root.addView(TextView(this).apply {
            text = "Телефон —\nчасть вашей системы."
            textSize = 27f
            setTextColor(white)
            setPadding(0, 20.dp(), 0, 8.dp())
        })
        root.addView(TextView(this).apply {
            text = "Агент принимает только ограниченные команды, которые вы отдельно подтвердили в панели NEXUS."
            textSize = 14f
            setTextColor(muted)
            setPadding(0, 0, 0, 24.dp())
        })
        serverInput = field("Адрес NEXUS, например http://192.168.1.10:8765")
        serverInput.setText(preferences.getString("server", "http://10.0.2.2:8765"))
        root.addView(serverInput, fieldParams())
        codeInput = field("Одноразовый код из панели")
        codeInput.inputType = android.text.InputType.TYPE_CLASS_NUMBER
        root.addView(codeInput, fieldParams().apply { topMargin = 10.dp() })
        val pairButton = Button(this).apply {
            text = "Сопрячь телефон"
            setTextColor(android.graphics.Color.rgb(7, 19, 16))
            setBackgroundColor(cyan)
            setOnClickListener { pair() }
        }
        root.addView(pairButton, fieldParams().apply { topMargin = 17.dp() })
        stateLabel = TextView(this).apply {
            text = "Не подключён"
            textSize = 12f
            setTextColor(muted)
            setPadding(0, 20.dp(), 0, 18.dp())
        }
        root.addView(stateLabel)
        root.addView(TextView(this).apply {
            text = "Доступные действия\n\n• Уровень заряда — чтение состояния батареи\n• Вибрация — короткий импульс после подтверждения\n\nЧтобы выключить агента, нажмите кнопку ниже или остановите постоянное уведомление."
            textSize = 13f
            setTextColor(muted)
            setPadding(14.dp(), 14.dp(), 14.dp(), 14.dp())
            setBackgroundColor(android.graphics.Color.rgb(15, 23, 33))
        })
        root.addView(Button(this).apply {
            text = "Остановить агента"
            setOnClickListener { stopAgent() }
        }, fieldParams().apply { topMargin = 16.dp() })
        setContentView(root)
        restoreAgent()
        requestNotificationPermission()
    }

    private fun field(hintText: String) = EditText(this).apply {
        hint = hintText
        textSize = 13f
        setSingleLine(true)
        setTextColor(android.graphics.Color.WHITE)
        setHintTextColor(android.graphics.Color.GRAY)
        setPadding(12.dp(), 10.dp(), 12.dp(), 10.dp())
        setBackgroundColor(android.graphics.Color.rgb(17, 26, 39))
    }

    private fun fieldParams() = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.MATCH_PARENT,
        LinearLayout.LayoutParams.WRAP_CONTENT,
    )

    private fun pair() {
        val baseUrl = serverInput.text.toString().trim().trimEnd('/')
        val code = codeInput.text.toString().trim()
        if (!baseUrl.startsWith("http://") && !baseUrl.startsWith("https://")) {
            stateLabel.text = "Введите полный HTTP(S) адрес сервера."
            return
        }
        if (code.length < 6) {
            stateLabel.text = "Введите одноразовый код из панели."
            return
        }
        stateLabel.text = "Выполняется сопряжение…"
        worker.execute {
            try {
                val result = ApiClient.request(
                    baseUrl,
                    "/api/agents/pair",
                    "POST",
                    body = org.json.JSONObject()
                        .put("code", code)
                        .put("name", "${Build.MANUFACTURER} ${Build.MODEL}".take(80))
                        .put("platform", "android"),
                )
                val id = result.getString("agent_id")
                val token = result.getString("token")
                preferences.edit().putString("server", baseUrl).putString("agent_id", id).putString("token", token).apply()
                runOnUiThread {
                    codeInput.text.clear()
                    stateLabel.text = "Защищённое сопряжение завершено. Агент работает."
                    startAgent(baseUrl, id, token)
                }
            } catch (error: Exception) {
                runOnUiThread { stateLabel.text = "Не удалось подключиться: ${error.message}" }
            }
        }
    }

    private fun restoreAgent() {
        val server = preferences.getString("server", null)
        val id = preferences.getString("agent_id", null)
        val token = preferences.getString("token", null)
        if (server != null && id != null && token != null) {
            stateLabel.text = "Сопряжённое устройство сохранено. Агент запускается."
            startAgent(server, id, token)
        }
    }

    private fun startAgent(server: String, id: String, token: String) {
        val serviceIntent = Intent(this, DeviceAgentService::class.java)
            .putExtra("server", server)
            .putExtra("agent_id", id)
            .putExtra("token", token)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(serviceIntent) else startService(serviceIntent)
    }

    private fun stopAgent() {
        stopService(Intent(this, DeviceAgentService::class.java))
        preferences.edit().remove("agent_id").remove("token").apply()
        stateLabel.text = "Агент остановлен и сопряжение забыто."
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 71)
        }
    }

    private fun Int.dp(): Int = (this * resources.displayMetrics.density).toInt()
}
