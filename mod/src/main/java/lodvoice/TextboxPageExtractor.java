package lodvoice;

import legend.game.types.LodString;
import legend.game.types.TextboxText84;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * Decodes live legend.game.types.TextboxText84 instances into exact dialogue pages
 * matching src/lod_spec.py decode_lod_pages() and tracks the active page via charIndex_30.
 */
public final class TextboxPageExtractor {
  private static final Set<String> NON_SPEAKER_FIRST_WORDS = Set.of(
    "the", "a", "an", "i", "we", "you", "they", "he", "she", "it", "this", "that",
    "these", "those", "here", "there", "where", "when", "what", "who", "why", "how",
    "if", "but", "and", "or", "so", "no", "yes", "not", "do", "don't", "did", "can",
    "can't", "will", "would", "could", "should", "must", "may", "might", "let", "let's",
    "please", "sorry", "thank", "thanks", "wait", "stop", "come", "go", "look", "listen",
    "watch", "be", "is", "are", "was", "were", "have", "has", "had", "my", "our", "your",
    "his", "her", "their", "its", "all", "some", "any", "every", "just", "only", "now",
    "then", "well", "oh", "ah", "hey", "hi", "hello", "goodbye", "bye", "hmm", "huh",
    "acquired", "obtained", "received", "found", "cannot", "inventory", "funds"
  );

  private static final Set<String> MINOR_WORDS = Set.of(
    "of", "the", "in", "at", "on", "to", "a", "an", "and", "for", "with", "mother", "father", "mom", "dad"
  );

  public record Page(int pageIndex, int startChar, int endChar, String speaker, String body, String firstLine) { }

  private TextboxPageExtractor() { }

  public static List<Page> extractPages(final TextboxText84 tb) {
    final List<Page> result = new ArrayList<>();
    if(tb == null || tb.str_24 == null) {
      return result;
    }

    final LodString str = tb.str_24;
    final int len = str.length();
    final boolean hasNameFlag = (tb.flags_08 & TextboxText84.HAS_NAME) != 0 || tb.type_04 == 4;

    final List<String> rawPages = new ArrayList<>();
    final List<Integer> pageStarts = new ArrayList<>();
    final List<Integer> pageEnds = new ArrayList<>();

    final StringBuilder buf = new StringBuilder();
    int curStart = 0;

    for(int i = 0; i < len; i++) {
      final int c = str.charAt(i);
      if(c == 0xa0ff || c == 0xffff) {
        break;
      }
      final int hi = c >>> 8;
      if(hi == TextboxText84.END) {
        break;
      } else if(hi == TextboxText84.LINE) {
        buf.append('\n');
      } else if(hi == TextboxText84.BUTTON || hi == TextboxText84.MUTLIBOX) {
        rawPages.add(buf.toString());
        pageStarts.add(curStart);
        pageEnds.add(i);
        buf.setLength(0);
        if(hi == TextboxText84.MUTLIBOX && i + 1 < len && (str.charAt(i + 1) >>> 8) == TextboxText84.LINE) {
          i++;
        }
        curStart = i + 1;
      } else if(hi == TextboxText84.VAR) {
        buf.append("<VAR:").append(c & 0xff).append('>');
      } else if(hi == TextboxText84.ACTION) {
        final int actionLen = c & 0xff;
        i += (actionLen + 1) / 2;
        buf.append("<ACT>");
      } else if(
        hi == TextboxText84.SPEED || hi == TextboxText84.PAUSE || hi == TextboxText84.COLOUR
          || hi == TextboxText84.X_OFFSET || hi == TextboxText84.Y_OFFSET
          || hi == TextboxText84.SAUTO || hi == TextboxText84.ELEMENT || hi == TextboxText84.ARROW
      ) {
        if(hi == TextboxText84.SAUTO && i + 1 < len && (str.charAt(i + 1) >>> 8) == TextboxText84.LINE) {
          i++;
        }
      } else {
        buf.append(LodString.fromLodChar(c));
      }
    }

    if(buf.length() > 0 || rawPages.isEmpty()) {
      rawPages.add(buf.toString());
      pageStarts.add(curStart);
      pageEnds.add(len);
    }

    String stickySpeaker = "";
    int outIdx = 0;
    for(int p = 0; p < rawPages.size(); p++) {
      final String raw = trimNewlines(rawPages.get(p));
      if(raw.trim().isEmpty()) {
        continue;
      }
      String speaker = "";
      String body = raw;
      final int nl = raw.indexOf('\n');
      if(nl >= 0) {
        final String first = raw.substring(0, nl).trim();
        final String rest = raw.substring(nl + 1);
        if(hasNameFlag && p == 0 && !first.isEmpty() && first.length() <= 34) {
          speaker = first;
          stickySpeaker = first;
          body = rest;
        } else if(looksLikeSpeakerHeader(first)) {
          speaker = first;
          stickySpeaker = first;
          body = rest;
        } else if(p > 0) {
          speaker = stickySpeaker;
        }
      } else if(p > 0) {
        speaker = stickySpeaker;
      }

      final String firstLine = extractFirstNonEmptyLine(body);
      result.add(new Page(outIdx++, pageStarts.get(p), pageEnds.get(p), speaker, body, firstLine));
    }

    return result;
  }

  public static Page findActivePage(final List<Page> pages, final int charIndex) {
    if(pages.isEmpty()) {
      return null;
    }
    Page chosen = pages.get(0);
    for(final Page p : pages) {
      if(charIndex >= p.startChar()) {
        chosen = p;
      } else {
        break;
      }
    }
    return chosen;
  }

  private static String trimNewlines(final String s) {
    int start = 0;
    int end = s.length();
    while(start < end && s.charAt(start) == '\n') start++;
    while(end > start && s.charAt(end - 1) == '\n') end--;
    return s.substring(start, end);
  }

  private static String extractFirstNonEmptyLine(final String s) {
    int pos = 0;
    while(pos < s.length()) {
      int nl = s.indexOf('\n', pos);
      if(nl < 0) nl = s.length();
      final String ln = s.substring(pos, nl).trim();
      if(!ln.isEmpty()) {
        return ln;
      }
      pos = nl + 1;
    }
    return "";
  }

  private static boolean looksLikeSpeakerHeader(final String line) {
    if(line.isEmpty() || line.length() > 34) {
      return false;
    }
    for(int i = 0; i < line.length(); i++) {
      final char ch = line.charAt(i);
      if(ch == '"' || ch == '?' || ch == '!' || ch == ',' || ch == ';' || ch == ':' || ch == '(' || ch == ')' || ch == '/') {
        return false;
      }
    }
    if(line.endsWith(".") && !line.startsWith("Mr.") && !line.startsWith("Mrs.") && !line.startsWith("Ms.") && !line.startsWith("Dr.")) {
      return false;
    }
    final String[] words = line.split("\\s+");
    if(words.length == 0 || words.length > 5) {
      return false;
    }
    if(NON_SPEAKER_FIRST_WORDS.contains(words[0].toLowerCase())) {
      return false;
    }
    for(int i = 0; i < words.length; i++) {
      final String w = words[i];
      if(w.isEmpty()) continue;
      if(i > 0 && MINOR_WORDS.contains(w.toLowerCase())) continue;
      if(!Character.isUpperCase(w.charAt(0))) {
        return false;
      }
    }
    return true;
  }
}
