package dev.hyperbionic.lab;

import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * Deterministic RFC 8259 JSON encoder/decoder matching Python's
 * {@code json.dumps(obj, sort_keys=True, separators=(",", ":"))}.
 * Zero Android dependencies so host JVM tests exercise the exact same code.
 */
public final class CanonicalJson {
    private CanonicalJson() {}

    public static byte[] encodeBytes(Object value) {
        return encode(value).getBytes(StandardCharsets.UTF_8);
    }

    static String encode(Object value) {
        StringBuilder sb = new StringBuilder(128);
        write(sb, value);
        return sb.toString();
    }

    @SuppressWarnings("unchecked")
    private static void write(StringBuilder sb, Object value) {
        if (value == null) {
            sb.append("null");
        } else if (value instanceof Boolean) {
            sb.append(((Boolean) value) ? "true" : "false");
        } else if (value instanceof Integer || value instanceof Long
                   || value instanceof Short || value instanceof Byte) {
            sb.append(value.toString());
        } else if (value instanceof Number) {
            double d = ((Number) value).doubleValue();
            if (!Double.isFinite(d)) throw new IllegalArgumentException("non-finite number");
            sb.append(Double.toString(d));
        } else if (value instanceof String) {
            writeString(sb, (String) value);
        } else if (value instanceof Map) {
            Map<String, Object> raw = (Map<String, Object>) value;
            TreeMap<String, Object> sorted = new TreeMap<>(raw);
            sb.append('{');
            boolean first = true;
            for (Map.Entry<String, Object> e : sorted.entrySet()) {
                if (!first) sb.append(',');
                first = false;
                writeString(sb, e.getKey());
                sb.append(':');
                write(sb, e.getValue());
            }
            sb.append('}');
        } else if (value instanceof List) {
            List<?> list = (List<?>) value;
            sb.append('[');
            for (int i = 0; i < list.size(); i++) {
                if (i > 0) sb.append(',');
                write(sb, list.get(i));
            }
            sb.append(']');
        } else {
            throw new IllegalArgumentException("unsupported JSON type: " + value.getClass());
        }
    }

    private static void writeString(StringBuilder sb, String s) {
        sb.append('"');
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"':  sb.append("\\\""); break;
                case '\\': sb.append("\\\\"); break;
                case '\b': sb.append("\\b"); break;
                case '\f': sb.append("\\f"); break;
                case '\n': sb.append("\\n"); break;
                case '\r': sb.append("\\r"); break;
                case '\t': sb.append("\\t"); break;
                default:
                    if (c < 0x20 || c >= 0x7f) {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
            }
        }
        sb.append('"');
    }

    static Object parse(String text) {
        Parser p = new Parser(text);
        Object v = p.value();
        p.skipWs();
        if (p.pos != p.len) throw new IllegalArgumentException("trailing JSON tokens");
        return v;
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> parseObject(String text) {
        Object v = parse(text);
        if (!(v instanceof Map)) throw new IllegalArgumentException("expected JSON object");
        return (Map<String, Object>) v;
    }

    static long asLong(Object v, String field) {
        if (v instanceof Number) return ((Number) v).longValue();
        throw new IllegalArgumentException("expected integer for " + field);
    }

    static int asInt(Object v, String field) {
        long l = asLong(v, field);
        if (l < Integer.MIN_VALUE || l > Integer.MAX_VALUE)
            throw new IllegalArgumentException("int overflow for " + field);
        return (int) l;
    }

    static String asString(Object v, String field) {
        if (v instanceof String) return (String) v;
        throw new IllegalArgumentException("expected string for " + field);
    }

    private static final class Parser {
        final String s;
        final int len;
        int pos;

        Parser(String s) {
            this.s = s;
            this.len = s.length();
        }

        void skipWs() {
            while (pos < len) {
                char c = s.charAt(pos);
                if (c == ' ' || c == '\t' || c == '\r' || c == '\n') pos++;
                else break;
            }
        }

        Object value() {
            skipWs();
            if (pos >= len) throw new IllegalArgumentException("unexpected end of JSON");
            char c = s.charAt(pos);
            if (c == '{') return object();
            if (c == '[') return array();
            if (c == '"') return string();
            if (c == 't') { expect("true"); return Boolean.TRUE; }
            if (c == 'f') { expect("false"); return Boolean.FALSE; }
            if (c == 'n') { expect("null"); return null; }
            if (c == '-' || (c >= '0' && c <= '9')) return number();
            throw new IllegalArgumentException("unexpected JSON char: " + c);
        }

        void expect(String lit) {
            if (!s.startsWith(lit, pos)) throw new IllegalArgumentException("expected " + lit);
            pos += lit.length();
        }

        Map<String, Object> object() {
            pos++; // '{'
            Map<String, Object> map = new LinkedHashMap<>();
            skipWs();
            if (pos < len && s.charAt(pos) == '}') { pos++; return map; }
            while (true) {
                skipWs();
                if (pos >= len || s.charAt(pos) != '"')
                    throw new IllegalArgumentException("expected object key");
                String key = string();
                skipWs();
                if (pos >= len || s.charAt(pos) != ':')
                    throw new IllegalArgumentException("expected ':'");
                pos++;
                map.put(key, value());
                skipWs();
                if (pos < len && s.charAt(pos) == ',') { pos++; continue; }
                if (pos < len && s.charAt(pos) == '}') { pos++; return map; }
                throw new IllegalArgumentException("expected ',' or '}'");
            }
        }

        List<Object> array() {
            pos++; // '['
            List<Object> list = new ArrayList<>();
            skipWs();
            if (pos < len && s.charAt(pos) == ']') { pos++; return list; }
            while (true) {
                list.add(value());
                skipWs();
                if (pos < len && s.charAt(pos) == ',') { pos++; continue; }
                if (pos < len && s.charAt(pos) == ']') { pos++; return list; }
                throw new IllegalArgumentException("expected ',' or ']'");
            }
        }

        String string() {
            pos++; // '"'
            StringBuilder sb = new StringBuilder();
            while (pos < len) {
                char c = s.charAt(pos++);
                if (c == '"') return sb.toString();
                if (c < 0x20) throw new IllegalArgumentException("unescaped control char");
                if (c != '\\') { sb.append(c); continue; }
                if (pos >= len) throw new IllegalArgumentException("dangling escape");
                char e = s.charAt(pos++);
                switch (e) {
                    case '"': case '\\': case '/': sb.append(e); break;
                    case 'b': sb.append('\b'); break;
                    case 'f': sb.append('\f'); break;
                    case 'n': sb.append('\n'); break;
                    case 'r': sb.append('\r'); break;
                    case 't': sb.append('\t'); break;
                    case 'u':
                        if (pos + 4 > len) throw new IllegalArgumentException("short \\u escape");
                        sb.append((char) Integer.parseInt(s.substring(pos, pos + 4), 16));
                        pos += 4;
                        break;
                    default: throw new IllegalArgumentException("bad escape: \\" + e);
                }
            }
            throw new IllegalArgumentException("unterminated string");
        }

        Number number() {
            int start = pos;
            if (s.charAt(pos) == '-') pos++;
            if (pos >= len) throw new IllegalArgumentException("bad number");
            if (s.charAt(pos) == '0') pos++;
            else if (s.charAt(pos) >= '1' && s.charAt(pos) <= '9') {
                while (pos < len && s.charAt(pos) >= '0' && s.charAt(pos) <= '9') pos++;
            } else throw new IllegalArgumentException("bad number");
            boolean fp = false;
            if (pos < len && s.charAt(pos) == '.') {
                fp = true;
                pos++;
                int d = pos;
                while (pos < len && s.charAt(pos) >= '0' && s.charAt(pos) <= '9') pos++;
                if (pos == d) throw new IllegalArgumentException("bad fraction");
            }
            if (pos < len && (s.charAt(pos) == 'e' || s.charAt(pos) == 'E')) {
                fp = true;
                pos++;
                if (pos < len && (s.charAt(pos) == '+' || s.charAt(pos) == '-')) pos++;
                int d = pos;
                while (pos < len && s.charAt(pos) >= '0' && s.charAt(pos) <= '9') pos++;
                if (pos == d) throw new IllegalArgumentException("bad exponent");
            }
            String raw = s.substring(start, pos);
            if (fp) return Double.valueOf(Double.parseDouble(raw));
            return Long.valueOf(Long.parseLong(raw));
        }
    }
}
