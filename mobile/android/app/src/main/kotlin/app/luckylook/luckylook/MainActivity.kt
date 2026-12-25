package app.luckylook.luckylook

import android.Manifest
import android.app.ActivityManager
import android.app.KeyguardManager
import android.app.PendingIntent
import android.app.usage.StorageStatsManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.CancellationSignal
import android.os.SystemClock
import android.os.storage.StorageManager
import android.provider.Settings
import android.provider.Telephony
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.google.zxing.integration.android.IntentIntegrator
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** What the app's screens (lib/main.dart) need from Android itself. */
class MainActivity : FlutterActivity() {
    private var channel: MethodChannel? = null
    private var smsAnswer: MethodChannel.Result? = null
    private var scanAnswer: MethodChannel.Result? = null
    private var unlockAnswer: MethodChannel.Result? = null

    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        channel = MethodChannel(engine.dartExecutor.binaryMessenger, "luckylook")
        channel?.setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "health" -> result.success(health())
                    "name" -> result.success(model())
                    "scan" -> scan(result)
                    "load" -> result.success(load())
                    "save" -> { save(call.arguments as String?); result.success(null) }
                    "loadMoney" -> result.success(if (moneyFile.exists()) String(open(moneyFile.readBytes())) else null)
                    "saveMoney" -> {
                        val part = File(filesDir, "money.new")
                        part.writeBytes(seal((call.arguments as String).toByteArray()))
                        if (!part.renameTo(moneyFile)) throw java.io.IOException("The transactions couldn't be saved.")
                        result.success(null)
                    }
                    "messages" -> {
                        val after = call.argument<Number>("after")!!.toLong()
                        val days = call.argument<Number>("days")!!.toLong()
                        Thread {
                            try { val got = messages(after, days); runOnUiThread { result.success(got) } }
                            catch (e: Exception) { runOnUiThread { result.error("messages", e.message, null) } }
                        }.start()
                    }
                    "message" -> result.success(message((call.arguments as Number).toLong()))
                    "unlock" -> unlock(result)
                    "sms" -> result.success(sms())
                    "askSms" -> if (sms() == "granted" || smsAnswer != null) result.success(sms()) else {
                        smsAnswer = result
                        requestPermissions(arrayOf(Manifest.permission.READ_SMS), SMS)
                    }
                    "version" -> result.success(packageManager.getPackageInfo(packageName, 0).longVersionCode)
                    "folder" -> result.success(cacheDir.path)
                    "mayInstall" -> result.success(packageManager.canRequestPackageInstalls())
                    "allowInstall" -> {
                        startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.fromParts("package", packageName, null)))
                        result.success(null)
                    }
                    "install" -> {
                        val file = File(call.argument<String>("file")!!)
                        val quiet = call.argument<Boolean>("quiet")!!
                        Thread { try { install(file, quiet) } catch (e: Exception) { said(e.message ?: "$e") } }.start()
                        result.success(null)
                    }
                    "appInfo" -> {
                        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            } catch (e: Exception) {
                result.error("android", e.message, null)
            }
        }
    }

    // ---- how the phone is ----

    private fun model() = if (Build.MODEL.startsWith(Build.MANUFACTURER, true)) Build.MODEL
        else Build.MANUFACTURER.replaceFirstChar { it.uppercase() } + " " + Build.MODEL

    private fun health(): Map<String, Any?> {
        val b = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        fun num(key: String) = b?.getIntExtra(key, -1) ?: -1
        val disk = getSystemService(StorageStatsManager::class.java)
        val ram = ActivityManager.MemoryInfo().also { getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        return mapOf(
            "level" to num(BatteryManager.EXTRA_LEVEL) * 100 / maxOf(num(BatteryManager.EXTRA_SCALE), 1),
            "charging" to (num(BatteryManager.EXTRA_PLUGGED) > 0),
            "temp" to num(BatteryManager.EXTRA_TEMPERATURE) / 10.0,
            "volt" to num(BatteryManager.EXTRA_VOLTAGE),
            "cycles" to if (Build.VERSION.SDK_INT >= 34) num(BatteryManager.EXTRA_CYCLE_COUNT) else -1,
            "condition" to when (num(BatteryManager.EXTRA_HEALTH)) {
                BatteryManager.BATTERY_HEALTH_GOOD -> "Good"
                BatteryManager.BATTERY_HEALTH_OVERHEAT -> "Too hot"
                BatteryManager.BATTERY_HEALTH_DEAD -> "Worn out"
                BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE -> "Voltage too high"
                BatteryManager.BATTERY_HEALTH_COLD -> "Too cold"
                BatteryManager.BATTERY_HEALTH_UNSPECIFIED_FAILURE -> "Failing"
                else -> "Unknown"
            },
            "free" to disk.getFreeBytes(StorageManager.UUID_DEFAULT),
            "total" to disk.getTotalBytes(StorageManager.UUID_DEFAULT),
            "ramFree" to ram.availMem,
            "ramTotal" to ram.totalMem,
            "up" to SystemClock.elapsedRealtime(),
            "model" to model(),
            "android" to Build.VERSION.RELEASE,
            "patch" to Build.VERSION.SECURITY_PATCH,
        )
    }

    // ---- updating itself ----

    private fun said(text: String) = runOnUiThread { channel?.invokeMethod("installSaid", text) }

    /** Hands a new version of this app to Android. Android asks the owner the first time; later updates of itself it
     *  may let through without. quiet: only if it needn't ask (the app isn't in front, so it couldn't). */
    private fun install(file: File, quiet: Boolean) {
        val installer = packageManager.packageInstaller
        installer.mySessions.forEach { installer.abandonSession(it.sessionId) }  // (an earlier try that wasn't finished)
        val how = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(packageName)
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val id = installer.createSession(how)
        installer.openSession(id).use { s ->
            s.openWrite("app", 0, file.length()).use { out -> file.inputStream().use { it.copyTo(out) }; s.fsync(out) }
            val back = Intent(this, Installed::class.java).putExtra("quiet", quiet)
            s.commit(PendingIntent.getBroadcast(this, id, back, PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)).intentSender)
        }
    }

    /** What Android says about it. (When it worked, this app has already been replaced and closed.) */
    class Installed : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            when (i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
                PackageInstaller.STATUS_SUCCESS -> {}
                PackageInstaller.STATUS_PENDING_USER_ACTION -> if (!i.getBooleanExtra("quiet", true)) {
                    @Suppress("DEPRECATION")
                    val ask = i.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
                    if (ask != null) c.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
                PackageInstaller.STATUS_FAILURE_ABORTED -> {}  // the owner said no, or a newer try took its place
                else -> here?.said("Android didn't install it: ${i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}")
            }
        }
    }

    override fun onStart() { super.onStart(); here = this }
    override fun onDestroy() { if (here === this) here = null; super.onDestroy() }

    // ---- the pairing code ----

    private fun scan(result: MethodChannel.Result) {
        if (scanAnswer != null) { result.success(null); return }  // (pressed twice)
        IntentIntegrator(this).setDesiredBarcodeFormats(IntentIntegrator.QR_CODE).setBeepEnabled(false).setOrientationLocked(false)
            .setPrompt("Point at the code in LuckyLook on your PC").initiateScan()
        scanAnswer = result  // (after it opened: if it can't, the call above says why)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(code: Int, resultCode: Int, data: Intent?) {
        if (code == UNLOCK) { unlockAnswer?.success(resultCode == RESULT_OK); unlockAnswer = null; return }
        if (code != IntentIntegrator.REQUEST_CODE) { super.onActivityResult(code, resultCode, data); return }
        val answer = scanAnswer ?: return
        scanAnswer = null
        if (data?.getBooleanExtra("MISSING_CAMERA_PERMISSION", false) == true)
            answer.error("camera", "Without the camera it can't scan. Allow it in Android's settings for LuckyLook, or type the code instead.", null)
        else answer.success(IntentIntegrator.parseActivityResult(code, resultCode, data)?.contents)
    }

    // ---- the PC's key: encrypted with one that never leaves Android's keystore ----

    private val prefs get() = getSharedPreferences("pc", Context.MODE_PRIVATE)

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey("pc", null) as SecretKey?)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder("pc", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }

    private fun save(text: String?) {
        if (text == null) { prefs.edit().clear().apply(); return }
        prefs.edit().putString("pc", Base64.encodeToString(seal(text.toByteArray()), Base64.NO_WRAP)).apply()
    }

    private fun load(): String? {
        return String(open(Base64.decode(prefs.getString("pc", null) ?: return null, Base64.NO_WRAP)))
    }

    private fun seal(plain: ByteArray): ByteArray {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, secret()) }
        return c.iv + c.doFinal(plain)
    }

    private fun open(kept: ByteArray): ByteArray {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, kept, 0, 12)) }
        return c.doFinal(kept, 12, kept.size - 12)
    }

    // ---- money: bank messages, and the lock in front of what was found in them ----

    private val moneyFile get() = File(filesDir, "money")

    /** Messages that could be about money. A person's messages come from a number: those are left out right here, and
     *  so is everything that doesn't speak of an amount. */
    private fun messages(after: Long, days: Long): List<Map<String, Any>> {
        val got = mutableListOf<Map<String, Any>>()
        val since = System.currentTimeMillis() - days * 86_400_000
        val money = Regex("(?i)\\b(rs|inr)|debited|credited|₹")
        contentResolver.query(Telephony.Sms.Inbox.CONTENT_URI, arrayOf("_id", "address", "date", "body"), "_id > ? AND date > ?", arrayOf("$after", "$since"), "_id")?.use { c ->
            while (c.moveToNext()) {
                val from = c.getString(1) ?: continue
                val text = c.getString(3) ?: continue
                if (from.none { it.isLetter() } || from.contains('@') || from.endsWith("-P", true) || !money.containsMatchIn(text)) continue
                got += mapOf("id" to c.getLong(0), "at" to c.getLong(2), "text" to text.take(1000))
            }
        }
        return got
    }

    /** One message again, to show the owner where a payment came from. */
    private fun message(id: Long): String? =
        contentResolver.query(Telephony.Sms.Inbox.CONTENT_URI, arrayOf("address", "body"), "_id = ?", arrayOf("$id"), null)?.use { if (it.moveToFirst()) "${it.getString(0)}\n\n${it.getString(1)}" else null }

    /** Fingerprint, face or the phone's own lock. A phone without any lock has nothing to ask for. */
    private fun unlock(result: MethodChannel.Result) {
        val guard = getSystemService(KeyguardManager::class.java)
        if (Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false)  // (no amounts in the list of open apps)
        if (!guard.isDeviceSecure) { result.success(true); return }
        if (Build.VERSION.SDK_INT < 30) {
            if (unlockAnswer != null) { result.success(false); return }
            @Suppress("DEPRECATION")
            startActivityForResult(guard.createConfirmDeviceCredentialIntent("LuckyLook", "Unlock your transactions"), UNLOCK)
            unlockAnswer = result
            return
        }
        var said = false
        fun say(ok: Boolean) { if (!said) { said = true; result.success(ok) } }
        BiometricPrompt.Builder(this).setTitle("Your transactions")
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK or BiometricManager.Authenticators.DEVICE_CREDENTIAL).build()
            .authenticate(CancellationSignal(), mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(r: BiometricPrompt.AuthenticationResult) = say(true)
                override fun onAuthenticationError(code: Int, text: CharSequence) = say(false)
            })
    }

    // ---- message access ----

    private fun sms() = if (checkSelfPermission(Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED) "granted" else "denied"

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        if (code == SMS) { smsAnswer?.success(sms()); smsAnswer = null }
    }

    private companion object {
        const val SMS = 7
        const val UNLOCK = 8
        var here: MainActivity? = null
    }
}
