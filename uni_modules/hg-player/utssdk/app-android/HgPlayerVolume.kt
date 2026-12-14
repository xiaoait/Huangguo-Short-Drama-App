package uts.sdk.modules.hgPlayer

import android.content.Context
import android.media.AudioManager
import io.dcloud.uts.UTSAndroid
import kotlin.math.roundToInt

/**
 * 媒体音量（STREAM_MUSIC）比例读写。
 * 不带 FLAG_SHOW_UI，提示由播放器自己的 HUD 显示，避免系统音量条叠层。
 */
object HgPlayerVolume {

    private fun audioManager(): AudioManager? {
        val act = UTSAndroid.getUniActivity() ?: return null
        return act.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
    }

    fun getRatio(): Number {
        val am = audioManager() ?: return -1
        val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        if (max <= 0) {
            return -1
        }
        return am.getStreamVolume(AudioManager.STREAM_MUSIC).toDouble() / max.toDouble()
    }

    fun setRatio(ratio: Number): Number {
        val am = audioManager() ?: return -1
        val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        if (max <= 0) {
            return -1
        }
        var r = ratio.toDouble()
        if (r < 0.0) {
            r = 0.0
        }
        if (r > 1.0) {
            r = 1.0
        }
        val index = (r * max.toDouble()).roundToInt()
        am.setStreamVolume(AudioManager.STREAM_MUSIC, index, 0)
        return am.getStreamVolume(AudioManager.STREAM_MUSIC).toDouble() / max.toDouble()
    }
}
