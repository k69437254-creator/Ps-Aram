package com.xstreaming.nano;

import android.util.Log;

/**
 * Minimal JNI probe for the pinned XStreaming nano-rs engine.
 * This class does not implement Xbox authentication or streaming.
 */
public final class NanoRustBridge {
    private static final String TAG = "NanoRustBridge";
    private static final boolean NATIVE_AVAILABLE;

    static {
        boolean loaded;
        try {
            System.loadLibrary("nano_rs");
            loaded = true;
            Log.i(TAG, "nano_rs loaded");
        } catch (UnsatisfiedLinkError error) {
            loaded = false;
            Log.e(TAG, "nano_rs could not be loaded", error);
        }
        NATIVE_AVAILABLE = loaded;
    }

    private long nativeHandle;
    private boolean released;

    public NanoRustBridge() {
        nativeHandle = NATIVE_AVAILABLE ? nativeCreateBridge() : 0L;
        Log.i(
            TAG,
            "probe created: nativeAvailable=" + NATIVE_AVAILABLE
                + ", handle=" + nativeHandle
        );
    }

    public synchronized boolean isNativeAvailable() {
        return NATIVE_AVAILABLE && nativeHandle != 0L && !released;
    }

    public synchronized void release() {
        if (released) {
            return;
        }

        released = true;
        long handle = nativeHandle;
        nativeHandle = 0L;

        if (handle != 0L) {
            nativeDestroyBridge(handle);
        }
    }

    // Names and signatures match the upstream Rust JNI exports.
    private native long nativeCreateBridge();
    private static native void nativeDestroyBridge(long handle);
}
