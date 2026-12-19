package io.github.testbox017lab.monitor

import android.content.Context
import android.graphics.ImageDecoder
import android.net.Uri
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** «🖼 QR из фото»: QR-код со снимка экрана (бот прислал его на этот же телефон — камерой не отсканировать).
 *  ALLOCATOR_SOFTWARE — из hardware-bitmap пиксели не прочитать; большие снимки уменьшаются до ~1600 px. null — нет кода. */
suspend fun qrFromImage(ctx: Context, uri: Uri): String? = withContext(Dispatchers.Default) {
    try {
        val bmp = ImageDecoder.decodeBitmap(ImageDecoder.createSource(ctx.contentResolver, uri)) { dec, info, _ ->
            dec.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            val side = maxOf(info.size.width, info.size.height)
            if (side > 1600) {
                val k = 1600.0 / side
                dec.setTargetSize((info.size.width * k).toInt().coerceAtLeast(1), (info.size.height * k).toInt().coerceAtLeast(1))
            }
        }
        val px = IntArray(bmp.width * bmp.height)
        bmp.getPixels(px, 0, bmp.width, 0, 0, bmp.width, bmp.height)
        val src = RGBLuminanceSource(bmp.width, bmp.height, px)
        MultiFormatReader().decode(BinaryBitmap(HybridBinarizer(src)), mapOf(DecodeHintType.TRY_HARDER to true)).text
    } catch (e: Exception) {
        null
    }
}
