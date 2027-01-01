package com.yuvabiller.yuva_owner

import android.app.Activity
import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val picker = PairingPicker<MethodChannel.Result>()
    private val recovery = PairingRecovery<Map<String, String>>()
    private var pairChannel: MethodChannel? = null
    private var destroyed = false
    private var pendingRead: MethodChannel.Result? = null
    private val pickInvitation = 4901
    private val pickSales = 4902
    private val saveSales = 4903
    private var salesResult: MethodChannel.Result? = null
    private var salesBytes: ByteArray? = null

    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        MethodChannel(engine.dartExecutor.binaryMessenger, "kanakkupillai/command-vault").setMethodCallHandler { call, result ->
            try {
                val vault = PairingVault(this, command = true)
                when (call.method) {
                    "load" -> result.success(vault.load())
                    "save" -> { vault.save(call.arguments as String); result.success(null) }
                    "clear" -> { vault.clear(); result.success(null) }
                    else -> result.notImplemented()
                }
            } catch (_: Exception) {
                result.error("vault", "Trusted device storage unavailable", null)
            }
        }
        MethodChannel(engine.dartExecutor.binaryMessenger, "kanakkupillai/privacy").setMethodCallHandler { call, result ->
            if (call.method != "open") {
                result.notImplemented()
            } else {
                try {
                    val uri = android.net.Uri.parse(call.arguments as String)
                    require(uri.scheme == "https" && !uri.host.isNullOrBlank() &&
                        uri.userInfo == null && uri.fragment == null)
                    startActivity(Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE))
                    result.success(null)
                } catch (e: Exception) {
                    result.error("privacy", "Could not open privacy policy", null)
                }
            }
        }
        MethodChannel(engine.dartExecutor.binaryMessenger, "kanukku/terminal-draft").setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "read", "write", "clear" -> result.error("terminal", "Billing drafts unavailable in early access", null)
                    "share" -> {
                        val text = call.arguments as String
                        require(text.length <= 65536)
                        val intent = Intent(Intent.ACTION_SEND).setType("text/plain")
                            .putExtra(Intent.EXTRA_TEXT, text)
                        startActivity(Intent.createChooser(intent, "Share receipt"))
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            } catch (e: Exception) {
                result.error("terminal", "Could not access terminal draft", null)
            }
        }
        MethodChannel(engine.dartExecutor.binaryMessenger, "kanukku/preferences").setMethodCallHandler { call, result ->
            val prefs = getSharedPreferences("assistant_appearance", MODE_PRIVATE)
            when (call.method) {
                "getPalette" -> result.success(prefs.getString("palette", "classic"))
                "setPalette" -> {
                    val palette = call.arguments as? String
                    if (palette !in listOf("classic", "paper", "ink", "ezhuththaani", "chalkwood",
                        "traditionalWood", "stonedWood", "desktopLight", "desktopDark",
                        "burgundy", "midnight", "slateIndigo", "forestTeal", "assistantClassicDark",
                        "blackboardChalk")) {
                        result.error("palette", "Invalid palette", null)
                    } else {
                        prefs.edit().putString("palette", palette).apply()
                        result.success(null)
                    }
                }
                else -> result.notImplemented()
            }
        }
        MethodChannel(engine.dartExecutor.binaryMessenger, "kanukku/sales-files").setMethodCallHandler { call, result ->
            try {
                if (salesResult != null || picker.isPending() || pendingRead != null || recovery.busy()) {
                    result.error("busy", "A file picker is already open", null)
                } else when (call.method) {
                    "import" -> {
                        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
                            .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                        startActivityForResult(intent, pickSales)
                        salesResult = result
                    }
                    "export", "exportInvoice" -> {
                        val invoice = if (call.method == "exportInvoice") call.arguments as Map<*, *> else null
                        val id = if (invoice != null) (invoice["id"] as Number).toLong() else 0L
                        if (invoice != null) require(id > 0)
                        val bytes = ((invoice?.get("text") ?: call.arguments) as String).encodeToByteArray()
                        require(bytes.size <= 1048576)
                        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .setType(if (invoice != null) "text/plain" else "text/csv")
                            .putExtra(Intent.EXTRA_TITLE, if (invoice != null)
                                "KanakkuPillai-invoice-${id}.txt" else "KanakkuPillai-daily-sales.csv")
                        startActivityForResult(intent, saveSales)
                        salesBytes = bytes
                        salesResult = result
                    }
                    else -> result.notImplemented()
                }
            } catch (e: Exception) {
                result.error("file", "Could not open sales file picker", null)
            }
        }
        val channel = MethodChannel(engine.dartExecutor.binaryMessenger, "yuva/pair")
        pairChannel = channel
        channel.setMethodCallHandler { call, result ->
            val profile = PairingVault(this)
            try {
                when (call.method) {
                    "profile" -> result.success(profile.load())
                    "recover" -> result.success(recovery.take())
                    "save" -> {
                        profile.save(call.arguments as String)
                        result.success(null)
                    }
                    "clear" -> { profile.clear(); result.success(null) }
                    "choose" -> {
                        if (picker.isPending() || pendingRead != null || recovery.busy() || salesResult != null) {
                            result.error("busy", "File picker already open", null)
                        } else {
                            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
                                .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                            check(picker.begin(result))
                            try {
                                startActivityForResult(intent, pickInvitation)
                            } catch (e: Exception) {
                                picker.take()?.error("file", "Could not open pairing file picker", null)
                            }
                        }
                    }
                    else -> result.notImplemented()
                }
            } catch (e: Exception) {
                result.error("profile", "Could not access pairing profile", null)
            }
        }
    }

    override fun onCreate(savedInstanceState: android.os.Bundle?) {
        recovery.restore(savedInstanceState?.getBoolean("pairing_picker_pending", false) == true)
        super.onCreate(savedInstanceState)
        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
    }
    override fun onSaveInstanceState(outState: android.os.Bundle) {
        outState.putBoolean("pairing_picker_pending", picker.isPending() || pendingRead != null || recovery.needsRetryOnDeath())
        super.onSaveInstanceState(outState)
    }
    private fun finishRecovery(value: Map<String, String>) {
        if (!destroyed && recovery.finish(value)) {
            // Notification carries no secret. Flutter also drains at startup/resume,
            // so a result delivered before the channel is ready cannot be lost.
            pairChannel?.invokeMethod("recovered", null)
        }
    }
    override fun onResume() {
        super.onResume()
        if (recovery.expected()) {
            // Android normally delivers the pending Activity result before resume.
            // Allow a brief late delivery; then give an explicit retry notice.
            android.os.Handler(mainLooper).postDelayed({
                if (!destroyed && recovery.expireExpected()) {
                    finishRecovery(mapOf("status" to "interrupted"))
                }
            }, 3000)
        }
    }
    override fun onDestroy() {
        destroyed = true
        recovery.clear()
        pairChannel = null
        val unfinished = picker.take() ?: pendingRead
        pendingRead = null
        try { unfinished?.error("interrupted", "Pairing file selection was interrupted. Open the file again.", null) }
        catch (_: Exception) { /* The old Flutter engine may already be detached. */ }
        super.onDestroy()
    }
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == pickSales || requestCode == saveSales) {
            val callback = salesResult ?: return
            val bytes = salesBytes
            salesResult = null
            salesBytes = null
            val uri = data?.data
            if (resultCode != Activity.RESULT_OK || uri == null) {
                callback.success(null)
                return
            }
            Thread {
                try {
                    require(uri.scheme == "content")
                    val value: Any = if (requestCode == pickSales) {
                        val buffer = ByteArray(1048577)
                        var size = 0
                        contentResolver.openInputStream(uri)!!.use { input ->
                            while (size < buffer.size) {
                                val count = input.read(buffer, size, buffer.size - size)
                                if (count <= 0) break
                                size += count
                            }
                        }
                        require(size in 1..1048576)
                        buffer.decodeToString(0, size, throwOnInvalidSequence = true)
                    } else {
                        contentResolver.openOutputStream(uri)!!.use { it.write(requireNotNull(bytes)) }
                        true
                    }
                    runOnUiThread { callback.success(value) }
                } catch (e: Exception) {
                    runOnUiThread { callback.error("file", "Could not access sales file", null) }
                }
            }.start()
            return
        }
        if (requestCode != pickInvitation || destroyed) return
        val callback = picker.take()
        // The OS redelivers the result to the restored Activity. Consume the
        // system-delivered result once, even if Bundle state was unavailable;
        // ignore duplicate callbacks. A normal Intent launch never reaches this branch.
        if (callback == null && !recovery.acceptDelivered()) return
        if (callback != null) recovery.observeNormalResult()
        fun deliver(status: String, value: String? = null) {
            if (callback == null) {
                val recovered = if (value == null) mapOf("status" to status)
                    else mapOf("status" to status, "raw" to value)
                finishRecovery(recovered)
            } else if (!destroyed) {
                when (status) {
                    "ok" -> callback.success(value)
                    "cancelled" -> callback.success(null)
                    "missing" -> callback.error("file", "No readable pairing document was returned", null)
                    else -> callback.error("file", "Invalid pairing file", null)
                }
            }
        }
        if (resultCode != Activity.RESULT_OK) {
            deliver("cancelled")
            return
        }
        val uri = data?.data
        if (uri == null) {
            deliver("missing")
            return
        }
        pendingRead = callback
        Thread {
            try {
                val bytes = ByteArray(8193)
                var size = 0
                require(uri.scheme == "content")
                contentResolver.openInputStream(uri)!!.use { input ->
                    while (size < bytes.size) {
                        val count = input.read(bytes, size, bytes.size - size)
                        if (count <= 0) break
                        size += count
                    }
                }
                require(size in 1..8192)
                val value = bytes.decodeToString(0, size, throwOnInvalidSequence = true)
                runOnUiThread {
                    if (!destroyed && (callback == null || pendingRead === callback)) {
                        pendingRead = null
                        deliver("ok", value)
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    if (!destroyed && (callback == null || pendingRead === callback)) {
                        pendingRead = null
                        deliver("invalid")
                    }
                }
            }
        }.start()
    }
}
