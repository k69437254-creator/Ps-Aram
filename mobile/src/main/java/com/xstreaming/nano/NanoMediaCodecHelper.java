package com.xstreaming.nano;

import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.os.Build;
import android.util.Log;

/**
 * Selects a preferred hardware decoder when Android exposes reliable
 * codec acceleration information.
 *
 * If enumeration is unavailable or no hardware decoder is found, callers
 * retain Android's normal createDecoderByType() fallback.
 */
public final class NanoMediaCodecHelper {

    private static final String TAG = "NanoMediaCodecHelper";
    private static final String LOW_LATENCY_FEATURE = "low-latency";

    private NanoMediaCodecHelper() {
        // Utility class.
    }

    /**
     * Returns the preferred hardware decoder name for a MIME type.
     *
     * Returns null when no reliable hardware candidate is available.
     */
    public static String getPreferredDecoderName(String mimeType) {
        if (mimeType == null || mimeType.trim().isEmpty()) {
            return null;
        }

        // Hardware acceleration metadata is available starting with API 29.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            return null;
        }

        try {
            MediaCodecInfo bestInfo = null;
            int bestScore = Integer.MIN_VALUE;

            MediaCodecInfo[] codecs =
                    new MediaCodecList(MediaCodecList.REGULAR_CODECS)
                            .getCodecInfos();

            if (codecs == null) {
                return null;
            }

            for (MediaCodecInfo info : codecs) {
                if (info == null
                        || info.isEncoder()
                        || !supportsType(info, mimeType)) {
                    continue;
                }

                // Never force a software-only decoder. Android's default
                // decoder selection remains available as the fallback.
                if (!info.isHardwareAccelerated() || info.isSoftwareOnly()) {
                    continue;
                }

                MediaCodecInfo.CodecCapabilities capabilities =
                        info.getCapabilitiesForType(mimeType);

                int score = 100;

                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
                        && capabilities.isFeatureSupported(LOW_LATENCY_FEATURE)) {
                    score += 100;
                }

                if (info.isVendor()) {
                    score += 10;
                }

                if (score > bestScore
                        || (score == bestScore
                        && (bestInfo == null
                        || info.getName().compareToIgnoreCase(
                                bestInfo.getName()) < 0))) {
                    bestInfo = info;
                    bestScore = score;
                }
            }

            String selected = bestInfo == null ? null : bestInfo.getName();

            Log.i(TAG, "Preferred decoder mime="
                    + mimeType + " name=" + selected);

            return selected;

        } catch (RuntimeException error) {
            Log.w(TAG,
                    "Codec enumeration failed; using platform decoder for "
                            + mimeType,
                    error);
            return null;
        }
    }

    /**
     * Returns true only when the selected decoder explicitly advertises
     * Android's low-latency decoding feature for the requested MIME type.
     */
    public static boolean decoderSupportsLowLatency(
            String codecName,
            String mimeType) {

        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R
                || codecName == null
                || codecName.trim().isEmpty()
                || mimeType == null
                || mimeType.trim().isEmpty()) {
            return false;
        }

        try {
            MediaCodecInfo[] codecs =
                    new MediaCodecList(MediaCodecList.REGULAR_CODECS)
                            .getCodecInfos();

            if (codecs == null) {
                return false;
            }

            for (MediaCodecInfo info : codecs) {
                if (info == null
                        || info.isEncoder()
                        || !codecName.equals(info.getName())
                        || !supportsType(info, mimeType)) {
                    continue;
                }

                return info.getCapabilitiesForType(mimeType)
                        .isFeatureSupported(LOW_LATENCY_FEATURE);
            }

        } catch (RuntimeException error) {
            Log.w(TAG,
                    "Could not inspect low-latency support for " + codecName,
                    error);
        }

        return false;
    }

    private static boolean supportsType(
            MediaCodecInfo info,
            String mimeType) {

        String[] supportedTypes = info.getSupportedTypes();

        if (supportedTypes == null) {
            return false;
        }

        for (String type : supportedTypes) {
            if (type != null && type.equalsIgnoreCase(mimeType)) {
                return true;
            }
        }

        return false;
    }
}
