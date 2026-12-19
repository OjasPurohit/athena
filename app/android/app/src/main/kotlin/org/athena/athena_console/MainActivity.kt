package org.athena.athena_console

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.pm.PackageManager
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        val manager = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        val channel = "athena_priority"
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(NotificationChannel(channel, "Priority sessions",
                NotificationManager.IMPORTANCE_HIGH))
        }
        MethodChannel(engine.dartExecutor.binaryMessenger, "athena/alerts").setMethodCallHandler { call, result ->
            val needsPermission = Build.VERSION.SDK_INT >= 33 &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            when (call.method) {
                "permission" -> {
                    if (needsPermission) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 11)
                    result.success(null)
                }
                "alert" -> {
                    if (needsPermission) {
                        result.error("permission", "Notifications disabled", null)
                    } else {
                        val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, channel)
                            else Notification.Builder(this)
                        manager.notify(1, builder.setSmallIcon(android.R.drawable.ic_dialog_alert)
                            .setContentTitle("Athena")
                            .setContentText("Review a high-priority session in your queue.")
                            .setAutoCancel(true).build())
                        result.success(null)
                    }
                }
                else -> result.notImplemented()
            }
        }
    }
}
