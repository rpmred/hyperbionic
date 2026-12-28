package dev.hyperbionic.lab;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

/** Strict host-testable validator for guest browser-open URLs (http/https only). */
final class UrlValidator {
    static final int MAX_URL_LENGTH = 4096;

    static String validateHttpUrl(String raw) {
        if (raw == null) throw new IllegalArgumentException("missing url");
        String url = raw.trim();
        if (url.isEmpty()) throw new IllegalArgumentException("empty url");
        if (url.length() > MAX_URL_LENGTH) throw new IllegalArgumentException("url too long");
        for (int i = 0; i < url.length(); i++) {
            char c = url.charAt(i);
            if (c < 0x20 || c == 0x7f || Character.isWhitespace(c)) {
                throw new IllegalArgumentException("url contains control or whitespace character");
            }
        }
        URI uri;
        try {
            uri = new URI(url);
        } catch (URISyntaxException e) {
            throw new IllegalArgumentException("malformed url: " + e.getReason());
        }
        String scheme = uri.getScheme();
        if (scheme == null) throw new IllegalArgumentException("missing url scheme");
        String lower = scheme.toLowerCase(Locale.US);
        if (!"http".equals(lower) && !"https".equals(lower)) {
            throw new IllegalArgumentException("disallowed url scheme: " + lower);
        }
        String host = uri.getHost();
        if (host == null || host.isEmpty()) {
            // Handle IPv6 or unusual authority without host parse if valid raw authority exists
            String auth = uri.getRawAuthority();
            if (auth == null || auth.isEmpty() || auth.startsWith("@")) {
                throw new IllegalArgumentException("missing url host");
            }
        }
        return url;
    }

    private UrlValidator() {}
}
