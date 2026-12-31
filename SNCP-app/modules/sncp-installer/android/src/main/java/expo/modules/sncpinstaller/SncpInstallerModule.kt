package expo.modules.sncpinstaller

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.File

class SncpInstallerModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  override fun definition() = ModuleDefinition {
    Name("SncpInstaller")

    AsyncFunction("canInstall") {
      Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()
    }

    AsyncFunction("openSettings") {
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        launch(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
      }
    }

    AsyncFunction("install") { filename: String, build: Int ->
      require(Regex("sncp-update-[0-9]+-[0-9]+[.]apk").matches(filename))
      val apk = File(context.cacheDir, filename)
      if (!validUpdate(apk, build)) {
        "invalid"
      } else if (Build.VERSION.SDK_INT >= 26 && !context.packageManager.canRequestPackageInstalls()) {
        "permission"
      } else {
        // 仅向系统安装界面临时授予这一个缓存文件的读取权，复用 Expo 文件提供器。
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.FileSystemFileProvider", apk)
        launch(Intent(Intent.ACTION_VIEW).apply {
          setDataAndType(uri, "application/vnd.android.package-archive")
          addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        })
        "opened"
      }
    }
  }

  private fun launch(intent: Intent) {
    val activity = appContext.currentActivity ?: throw Exceptions.MissingActivity()
    activity.startActivity(intent)
  }

  @Suppress("DEPRECATION")
  private fun validUpdate(apk: File, build: Int): Boolean {
    val manager = context.packageManager
    val flags = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
    val next = manager.getPackageArchiveInfo(apk.absolutePath, flags) ?: return false
    val current = manager.getPackageInfo(context.packageName, flags)
    if (next.packageName != current.packageName || next.versionCode != build || build <= current.versionCode) return false

    // 直发 APK 仅接受与本机版本相同的签名者，系统安装器再做完整安装校验。
    fun signers(info: PackageInfo) = if (Build.VERSION.SDK_INT >= 28) {
      info.signingInfo?.apkContentsSigners?.toSet()
    } else {
      info.signatures?.toSet()
    }
    val trusted = signers(current)
    return !trusted.isNullOrEmpty() && trusted == signers(next)
  }
}
