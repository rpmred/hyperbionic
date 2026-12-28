package dev.hyperbionic.lab;

import android.opengl.*;
import java.nio.*;
import java.util.Map;
import static android.opengl.EGL14.*;
import static android.opengl.GLES20.*;

/** Diagnostic texture round trip on the HTTP worker thread. No window or global GL state. */
final class GuestGraphics {
    private GuestGraphics() {}

    static boolean valid(byte[] frame) {
        if (frame.length < 12) return false;
        ByteBuffer b = ByteBuffer.wrap(frame).order(ByteOrder.LITTLE_ENDIAN);
        int width = b.getInt(), height = b.getInt();
        return width > 0 && height > 0 && width <= 4096 && height <= 4096
            && (long)width * height * 4 == b.remaining();
    }

    private static void check(boolean ok) {
        if (!ok) throw new IllegalStateException("offscreen GLES unavailable");
    }

    static synchronized Map<String, Object> probe(byte[] frame) {
        EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
        check(display != EGL_NO_DISPLAY && eglInitialize(display, null, 0, null, 0));
        EGLContext context = EGL_NO_CONTEXT;
        EGLSurface surface = EGL_NO_SURFACE;
        try {
            EGLConfig[] configs = new EGLConfig[1];
            int[] n = new int[1];
            int[] attrs = {EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE,
                EGL_PBUFFER_BIT, EGL_NONE};
            check(eglChooseConfig(display, attrs, 0, configs, 0, 1, n, 0) && n[0] > 0);
            context = eglCreateContext(display, configs[0], EGL_NO_CONTEXT,
                new int[]{EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE}, 0);
            check(context != EGL_NO_CONTEXT);
            surface = eglCreatePbufferSurface(display, configs[0],
                new int[]{EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE}, 0);
            check(surface != EGL_NO_SURFACE && eglMakeCurrent(display, surface, surface, context));
            ByteBuffer input = ByteBuffer.wrap(frame).order(ByteOrder.LITTLE_ENDIAN);
            int w = input.getInt(), h = input.getInt();
            ByteBuffer rgba = ByteBuffer.allocateDirect(input.remaining()).order(ByteOrder.LITTLE_ENDIAN);
            while (input.hasRemaining()) {
                int p = input.getInt();
                rgba.put((byte)(p >> 16)).put((byte)(p >> 8)).put((byte)p).put((byte)255);
            }
            rgba.flip();
            glGenTextures(1, n, 0);
            int texture = n[0];
            glBindTexture(GL_TEXTURE_2D, texture);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
            glGenFramebuffers(1, n, 0);
            glBindFramebuffer(GL_FRAMEBUFFER, n[0]);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
            check(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
            ByteBuffer pixels = ByteBuffer.allocateDirect(rgba.capacity());
            glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
            check(glGetError() == GL_NO_ERROR && rgba.equals(pixels));
            return Map.of("renderer", glGetString(GL_RENDERER), "verifiedPixels", w * h);
        } finally {
            eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
            if (surface != EGL_NO_SURFACE) eglDestroySurface(display, surface);
            if (context != EGL_NO_CONTEXT) eglDestroyContext(display, context);
            eglTerminate(display);
            eglReleaseThread();
        }
    }
}
