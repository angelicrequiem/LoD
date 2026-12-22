package lodvoice;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.HashMap;
import java.util.Map;

/**
 * Multi-tier FNV-1a 64-bit lookup index matching src/lod_spec.py & src/build_pack.py byte-for-byte.
 */
public final class VoiceIndex {
  private static final long FNV_OFFSET_BASIS = 0xcbf29ce484222325L;
  private static final long FNV_PRIME = 0x100000001b3L;

  private final Path voicesRoot;
  private final Path logPath;
  private final boolean debugLog;
  private final Map<Long, String> entries = new HashMap<>();
  private long lastModifiedMs = -1L;

  public VoiceIndex(final Path voicesRoot) {
    this.voicesRoot = voicesRoot;
    this.logPath = voicesRoot.getParent() != null
      ? voicesRoot.getParent().resolve("lod_voice.log")
      : Path.of("lod_voice.log");
    final String env = System.getenv("LOD_VOICE_LOG");
    this.debugLog = env != null && ("1".equals(env.trim()) || "true".equalsIgnoreCase(env.trim()));
  }

  public Path getVoicesRoot() {
    return this.voicesRoot;
  }

  public int size() {
    return this.entries.size();
  }

  public synchronized void reloadIfChanged() {
    final Path tsv = this.voicesRoot.resolve("voice_index.tsv");
    if(!Files.isRegularFile(tsv)) {
      return;
    }
    try {
      final long mod = Files.getLastModifiedTime(tsv).toMillis();
      if(mod == this.lastModifiedMs) {
        return;
      }
      final Map<Long, String> loaded = new HashMap<>();
      try(final BufferedReader br = Files.newBufferedReader(tsv, StandardCharsets.UTF_8)) {
        String line;
        while((line = br.readLine()) != null) {
          if(line.isEmpty() || line.charAt(0) == '#') {
            continue;
          }
          final int tab = line.indexOf('\t');
          if(tab <= 0 || tab + 1 >= line.length()) {
            continue;
          }
          final long hash = Long.parseUnsignedLong(line.substring(0, tab).trim(), 16);
          final String relPath = line.substring(tab + 1).trim();
          loaded.put(hash, relPath);
        }
      }
      this.entries.clear();
      this.entries.putAll(loaded);
      this.lastModifiedMs = mod;
      this.log("Loaded voice_index.tsv (" + this.entries.size() + " keys) from " + tsv);
    } catch(final Exception ignored) {
      // Non-fatal: keep existing index
    }
  }

  public synchronized Path lookup(
    final int submapId,
    final int submapCut,
    final boolean isBattle,
    final String speakerRaw,
    final String fullBodyRaw,
    final String firstLineRaw
  ) {
    final String sm = isBattle || submapId <= 0 ? "BATTLE" : String.format("SM%02d", submapId);
    final String cutTag = (!isBattle && submapId > 0 && submapCut > 0)
      ? String.format("SM%02d_C%03d", submapId, submapCut)
      : "";
    final String spk = normalizeText(speakerRaw);
    final String full = normalizeText(fullBodyRaw);
    final String first = normalizeText(firstLineRaw);

    if(full.isEmpty() && first.isEmpty()) {
      return null;
    }

    String rel = null;
    // Tier 0: exact submap + cut (prevents cross-cut collisions within the same submap)
    if(!cutTag.isEmpty()) {
      if(!spk.isEmpty() && !full.isEmpty()) {
        rel = this.get(cutTag + "|" + spk + "|" + full);
        if(rel == null) rel = this.get(cutTag + "|" + spk + "|" + spk + " " + full);
        if(rel == null) rel = this.get(cutTag + "|" + spk + " " + full);
      }
      if(rel == null && !full.isEmpty()) {
        rel = this.get(cutTag + "|" + full);
      }
      if(rel == null && !spk.isEmpty() && !first.isEmpty()) {
        rel = this.get(cutTag + "|" + spk + "|" + first);
      }
      if(rel == null && !first.isEmpty()) {
        rel = this.get(cutTag + "|" + first);
      }
    }

    // Tier 1-4: submap-level fallback
    if(rel == null && !spk.isEmpty() && !full.isEmpty()) {
      rel = this.get(sm + "|" + spk + "|" + full);
      if(rel == null) rel = this.get(sm + "|" + spk + "|" + spk + " " + full);
      if(rel == null) rel = this.get(sm + "|" + spk + " " + full);
    }
    if(rel == null && !full.isEmpty()) {
      rel = this.get(sm + "|" + full);
    }
    if(rel == null && !spk.isEmpty() && !first.isEmpty()) {
      rel = this.get(sm + "|" + spk + "|" + first);
    }
    if(rel == null && !first.isEmpty()) {
      rel = this.get(sm + "|" + first);
    }
    if(rel == null && !spk.isEmpty() && !full.isEmpty()) {
      rel = this.get(spk + "|" + full);
      if(rel == null) rel = this.get(spk + " " + full);
    }
    if(rel == null && !full.isEmpty()) {
      rel = this.get(full);
    }

    if(this.debugLog) {
      this.log(String.format("[%s] spk=%s | text=%s -> %s",
        cutTag.isEmpty() ? sm : cutTag, spk.isEmpty() ? "(none)" : spk, full, rel == null ? "MISS" : rel));
    }

    if(rel == null) {
      return null;
    }
    final Path resolved = this.voicesRoot.resolve(rel);
    return Files.isRegularFile(resolved) ? resolved : null;
  }

  public synchronized Path lookup(
    final int submapId,
    final boolean isBattle,
    final String speakerRaw,
    final String fullBodyRaw,
    final String firstLineRaw
  ) {
    return this.lookup(submapId, 0, isBattle, speakerRaw, fullBodyRaw, firstLineRaw);
  }

  private String get(final String key) {
    return this.entries.get(fnv1a64(key));
  }

  public static long fnv1a64(final String text) {
    long h = FNV_OFFSET_BASIS;
    final byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
    for(final byte b : bytes) {
      h ^= (b & 0xffL);
      h *= FNV_PRIME;
    }
    return h;
  }

  public static String fnv1a64Hex(final String text) {
    return String.format("%016x", fnv1a64(text));
  }

  /**
   * Identical to Python src/lod_spec.py normalize_text():
   * strips <...> tags, removes apostrophes, lowercases ASCII, collapses non-alnum to single spaces.
   */
  public static String normalizeText(final String input) {
    if(input == null || input.isEmpty()) {
      return "";
    }
    final StringBuilder stripped = new StringBuilder(input.length());
    boolean inTag = false;
    for(int i = 0; i < input.length(); i++) {
      final char ch = input.charAt(i);
      if(ch == '<') {
        inTag = true;
        stripped.append(' ');
      } else if(ch == '>') {
        inTag = false;
        stripped.append(' ');
      } else if(!inTag) {
        if(ch == '\'' || ch == '\u2019') {
          continue;
        }
        stripped.append(ch);
      }
    }

    final StringBuilder out = new StringBuilder(stripped.length());
    boolean prevSpace = true;
    for(int i = 0; i < stripped.length(); i++) {
      char ch = stripped.charAt(i);
      if(ch >= 'A' && ch <= 'Z') {
        ch = (char)(ch + ('a' - 'A'));
      }
      if((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9')) {
        out.append(ch);
        prevSpace = false;
      } else if(!prevSpace) {
        out.append(' ');
        prevSpace = true;
      }
    }
    int len = out.length();
    if(len > 0 && out.charAt(len - 1) == ' ') {
      out.setLength(len - 1);
    }
    return out.toString();
  }

  public void log(final String msg) {
    if(!this.debugLog) {
      return;
    }
    try {
      final Path parent = this.logPath.getParent();
      if(parent != null) {
        Files.createDirectories(parent);
      }
      final String ts = LocalTime.now().format(DateTimeFormatter.ofPattern("HH:mm:ss.SSS"));
      Files.writeString(
        this.logPath,
        "[" + ts + "] " + msg + System.lineSeparator(),
        StandardCharsets.UTF_8,
        StandardOpenOption.CREATE,
        StandardOpenOption.APPEND
      );
    } catch(final IOException ignored) {
    }
  }

  /** CLI helper used by automated tests to verify 100% Python <-> Java hash & normalization parity. */
  public static void main(final String[] args) {
    for(final String arg : args) {
      final String norm = normalizeText(arg);
      System.out.println(norm + "\t" + fnv1a64Hex(arg) + "\t" + fnv1a64Hex(norm));
    }
  }
}
