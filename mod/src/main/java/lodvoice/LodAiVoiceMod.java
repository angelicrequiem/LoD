package lodvoice;

import legend.core.GameEngine;
import legend.core.platform.input.InputAction;
import legend.core.platform.input.InputActionRegistryEvent;
import legend.core.platform.input.InputKey;
import legend.core.platform.input.KeyInputActivation;
import legend.game.EngineStates;
import legend.game.Scus94491BpeSegment_8005;
import legend.game.Scus94491BpeSegment_800b;
import legend.game.Text;
import legend.game.modding.coremod.config.VolumeConfigEntry;
import legend.game.modding.events.RenderEvent;
import legend.game.modding.events.engine.EngineStateChangeEvent;
import legend.game.modding.events.input.InputPressedEvent;
import legend.game.modding.events.input.RegisterDefaultInputBindingsEvent;
import legend.game.saves.BoolConfigEntry;
import legend.game.saves.ConfigCategory;
import legend.game.saves.ConfigEntry;
import legend.game.saves.ConfigRegistryEvent;
import legend.game.saves.ConfigStorageLocation;
import legend.game.saves.FloatConfigEntry;
import legend.game.types.LodString;
import legend.game.types.TextboxText84;
import legend.game.types.TextboxTextState;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;
import org.legendofdragoon.modloader.Mod;
import org.legendofdragoon.modloader.events.EventListener;
import org.legendofdragoon.modloader.registries.Registrar;
import org.legendofdragoon.modloader.registries.RegistryDelegate;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static legend.core.GameEngine.AUDIO_THREAD;
import static legend.core.GameEngine.CONFIG;

/**
 * Native Severed Chains AI Voice Mod.
 *
 * Hooks live dialogue textboxes via RenderEvent (zero game JAR modifications),
 * resolves each page through mods/lod_ai_voice/voices/voice_index.tsv, and streams
 * voiced MP3 clips directly through Severed Chains' OpenAL AudioThread with BGM ducking.
 */
@Mod(id = LodAiVoiceMod.MOD_ID, version = "^3.0.0")
@EventListener
public final class LodAiVoiceMod {
  public static final String MOD_ID = "lod_ai_voice";
  public static final String MOD_VERSION = readModVersion();
  private static final String GITHUB_LATEST_API = "https://api.github.com/repos/angelicrequiem/LoD/releases/latest";
  private static final Pattern TAG_NAME_PATTERN = Pattern.compile("\"tag_name\"\\s*:\\s*\"([^\"]+)\"");
  private static final Logger LOGGER = LogManager.getFormatterLogger(LodAiVoiceMod.class);

  private static String readModVersion() {
    try(final InputStream in = LodAiVoiceMod.class.getResourceAsStream("/lod_ai_voice/version.txt")) {
      if(in != null) {
        final String v = new String(in.readAllBytes(), StandardCharsets.UTF_8).trim();
        if(!v.isEmpty()) {
          return v;
        }
      }
    } catch(final Throwable ignored) {
    }
    return "1.1.0";
  }

  private static final Registrar<ConfigEntry<?>, ConfigRegistryEvent> CONFIG_REGISTRAR =
    new Registrar<>(GameEngine.REGISTRIES.config, MOD_ID);

  public static final RegistryDelegate<BoolConfigEntry> VOICE_ENABLED_CONFIG = CONFIG_REGISTRAR.register(
    "voice_enabled",
    () -> new BoolConfigEntry(true, ConfigStorageLocation.GLOBAL, ConfigCategory.AUDIO)
  );

  public static final RegistryDelegate<VolumeConfigEntry> VOICE_VOLUME_CONFIG = CONFIG_REGISTRAR.register(
    "voice_volume",
    VolumeConfigEntry::new
  );

  public static final RegistryDelegate<FloatConfigEntry> BGM_DUCKING_CONFIG = CONFIG_REGISTRAR.register(
    "bgm_ducking",
    () -> new FloatConfigEntry(0.55f, 0.05f, 0.15f, 0.15f, 1.0f, ConfigStorageLocation.GLOBAL, ConfigCategory.AUDIO)
  );

  public static final RegistryDelegate<BoolConfigEntry> LOUDNESS_NORMALIZE_CONFIG = CONFIG_REGISTRAR.register(
    "loudness_normalize",
    () -> new BoolConfigEntry(true, ConfigStorageLocation.GLOBAL, ConfigCategory.AUDIO)
  );

  public static final RegistryDelegate<BoolConfigEntry> CHECK_UPDATES_CONFIG = CONFIG_REGISTRAR.register(
    "check_updates",
    () -> new BoolConfigEntry(true, ConfigStorageLocation.GLOBAL, ConfigCategory.AUDIO)
  );

  private static final Registrar<InputAction, InputActionRegistryEvent> INPUT_ACTION_REGISTRAR =
    new Registrar<>(GameEngine.REGISTRIES.inputActions, MOD_ID);

  public static final RegistryDelegate<InputAction> INPUT_ACTION_REPLAY_VOICE = INPUT_ACTION_REGISTRAR.register(
    "replay_voice",
    InputAction::editable
  );

  private static VoiceIndex voiceIndex;
  private static VoiceAudioSource voiceSource;
  private static boolean initialized = false;

  // Live textbox tracking state
  private static int trackedBoxIdx = -1;
  private static LodString trackedLodString = null;
  private static List<TextboxPageExtractor.Page> trackedPages = List.of();
  private static int trackedPageIdx = -1;
  private static String lastTriggeredKey = "";
  private static int reloadCheckTick = 0;

  @EventListener
  public static void registerConfig(final ConfigRegistryEvent event) {
    CONFIG_REGISTRAR.registryEvent(event);
  }

  @EventListener
  public static void registerInputActions(final InputActionRegistryEvent event) {
    INPUT_ACTION_REGISTRAR.registryEvent(event);
  }

  @EventListener
  public static void registerDefaultInputBindings(final RegisterDefaultInputBindingsEvent event) {
    event.add(INPUT_ACTION_REPLAY_VOICE.get(), new KeyInputActivation(InputKey.F8));
  }

  @EventListener
  public static void onInputPressed(final InputPressedEvent event) {
    if(event.repeat || voiceSource == null || !getBoolConfig(VOICE_ENABLED_CONFIG, true)) {
      return;
    }
    if(event.action == INPUT_ACTION_REPLAY_VOICE.get()) {
      voiceSource.replayLastClip();
    }
  }

  @EventListener
  public static void onEngineStateChange(final EngineStateChangeEvent event) {
    resetTrackingAndFade();
  }

  @EventListener
  public static void onRender(final RenderEvent event) {
    ensureInitialized();

    final boolean enabled = getBoolConfig(VOICE_ENABLED_CONFIG, true);
    if(!enabled) {
      if(trackedBoxIdx != -1) {
        resetTrackingAndFade();
      }
      voiceSource.updateBgmDucking();
      return;
    }

    voiceSource.setVoiceVolume(getFloatConfig(VOICE_VOLUME_CONFIG, 1.0f));
    voiceSource.setBgmDuckFactor(getFloatConfig(BGM_DUCKING_CONFIG, 0.55f));
    voiceSource.setLoudnessNormalize(getBoolConfig(LOUDNESS_NORMALIZE_CONFIG, true));

    // Periodically check if voice_index.tsv was updated (every ~3 seconds at 60 FPS)
    if(++reloadCheckTick >= 180) {
      reloadCheckTick = 0;
      voiceIndex.reloadIfChanged();
    }

    // Scan all 8 engine textboxes for the active dialogue box
    int activeIdx = -1;
    TextboxText84 activeTb = null;
    for(int i = 0; i < Text.textboxText_800bdf38.length; i++) {
      final TextboxText84 tb = Text.textboxText_800bdf38[i];
      if(tb != null && tb.state_00 != null && tb.state_00 != TextboxTextState.UNINITIALIZED_0 && tb.str_24 != null) {
        // Prefer named dialogue boxes (HAS_NAME / type 4) if multiple boxes are visible simultaneously
        if(activeTb == null || ((tb.flags_08 & TextboxText84.HAS_NAME) != 0 && (activeTb.flags_08 & TextboxText84.HAS_NAME) == 0)) {
          activeIdx = i;
          activeTb = tb;
        }
      }
    }

    if(activeTb == null) {
      if(trackedBoxIdx != -1) {
        resetTrackingAndFade();
      }
      voiceSource.updateBgmDucking();
      return;
    }

    if(activeIdx != trackedBoxIdx || activeTb.str_24 != trackedLodString) {
      trackedBoxIdx = activeIdx;
      trackedLodString = activeTb.str_24;
      trackedPages = TextboxPageExtractor.extractPages(activeTb);
      trackedPageIdx = -1;
    }

    final TextboxPageExtractor.Page activePage = TextboxPageExtractor.findActivePage(trackedPages, activeTb.charIndex_30);
    if(activePage != null && activePage.pageIndex() != trackedPageIdx) {
      trackedPageIdx = activePage.pageIndex();
      triggerVoiceForPage(activePage);
    }

    voiceSource.updateBgmDucking();
  }

  private static void triggerVoiceForPage(final TextboxPageExtractor.Page page) {
    final int submapId = Scus94491BpeSegment_800b.submapId_800bd808;
    final int submapCut = Scus94491BpeSegment_8005.submapCut_80052c30;
    final boolean isBattle = isBattleEngineState();

    // Deduplicate dual-textbox scenes (e.g., Cut 676 CALL 200 opening box 5 + box 4 with identical text)
    final String triggerKey = submapId + "|" + submapCut + "|" + isBattle + "|" + page.speaker() + "|" + page.body();
    if(triggerKey.equals(lastTriggeredKey)) {
      return;
    }
    lastTriggeredKey = triggerKey;

    final Path clip = voiceIndex.lookup(
      submapId,
      submapCut,
      isBattle,
      page.speaker(),
      page.body(),
      page.firstLine()
    );
    if(clip != null) {
      LOGGER.info("Voice PLAY [SM%02d_C%03d] %s -> %s", submapId, submapCut, page.speaker().isEmpty() ? "(none)" : page.speaker(), clip.getFileName());
      voiceSource.playFileAsync(clip);
    } else {
      LOGGER.debug("Voice MISS [SM%02d_C%03d] spk=%s text=%s", submapId, submapCut, page.speaker(), page.firstLine());
      voiceSource.fadeOutNow();
    }
  }

  private static boolean isBattleEngineState() {
    try {
      final Object state = EngineStates.currentEngineState_8004dd04;
      if(state == null) return false;
      final String name = state.getClass().getSimpleName().toLowerCase();
      return name.contains("battle") || name.contains("combat");
    } catch(final Throwable ignored) {
      return false;
    }
  }

  private static void resetTrackingAndFade() {
    trackedBoxIdx = -1;
    trackedLodString = null;
    trackedPages = List.of();
    trackedPageIdx = -1;
    lastTriggeredKey = "";
    if(voiceSource != null) {
      voiceSource.fadeOutNow();
    }
  }

  private static void ensureInitialized() {
    if(initialized) {
      return;
    }
    initialized = true;
    final Path voicesRoot = Path.of("mods", MOD_ID, "voices");
    voiceIndex = new VoiceIndex(voicesRoot);
    voiceIndex.reloadIfChanged();
    voiceSource = AUDIO_THREAD.addSource(new VoiceAudioSource());
    LOGGER.info("Legend of Dragoon AI Voice Mod v%s initialized (%d index keys from %s)", MOD_VERSION, voiceIndex.size(), voicesRoot.toAbsolutePath());
    if(getBoolConfig(CHECK_UPDATES_CONFIG, true)) {
      startAsyncUpdateCheck();
    }
  }

  private static void startAsyncUpdateCheck() {
    final Thread t = new Thread(() -> {
      HttpURLConnection conn = null;
      try {
        conn = (HttpURLConnection)URI.create(GITHUB_LATEST_API).toURL().openConnection();
        conn.setRequestMethod("GET");
        conn.setConnectTimeout(5000);
        conn.setReadTimeout(5000);
        conn.setRequestProperty("Accept", "application/vnd.github+json");
        conn.setRequestProperty("User-Agent", "LoD-AI-Voice-Mod/" + MOD_VERSION);
        final int code = conn.getResponseCode();
        if(code == 404) {
          return;
        }
        if(code != 200) {
          LOGGER.debug("Update check returned HTTP %d", code);
          return;
        }
        final String body;
        try(final InputStream in = conn.getInputStream()) {
          body = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
        final Matcher m = TAG_NAME_PATTERN.matcher(body);
        if(m.find()) {
          final String remoteTag = m.group(1).trim();
          if(isNewerVersion(remoteTag, MOD_VERSION)) {
            LOGGER.info("AI Voice Mod UPDATE AVAILABLE: %s (installed v%s) — https://github.com/angelicrequiem/LoD/releases", remoteTag, MOD_VERSION);
          } else {
            LOGGER.info("AI Voice Mod is up to date (%s).", remoteTag);
          }
        }
      } catch(final Throwable ignored) {
        // Offline or network restricted — never disrupt gameplay
      } finally {
        if(conn != null) {
          conn.disconnect();
        }
      }
    }, "LOD_VOICE_UPDATE_CHECK");
    t.setDaemon(true);
    t.start();
  }

  private static boolean isNewerVersion(final String remoteTag, final String localVer) {
    final String[] r = remoteTag.replaceFirst("^[vV]", "").split("\\.");
    final String[] l = localVer.replaceFirst("^[vV]", "").split("\\.");
    final int len = Math.max(r.length, l.length);
    for(int i = 0; i < len; i++) {
      final int rv = i < r.length ? parseIntPrefix(r[i]) : 0;
      final int lv = i < l.length ? parseIntPrefix(l[i]) : 0;
      if(rv != lv) {
        return rv > lv;
      }
    }
    return false;
  }

  private static int parseIntPrefix(final String s) {
    int val = 0;
    for(int i = 0; i < s.length(); i++) {
      final char ch = s.charAt(i);
      if(ch >= '0' && ch <= '9') {
        val = val * 10 + (ch - '0');
      } else {
        break;
      }
    }
    return val;
  }

  private static boolean getBoolConfig(final RegistryDelegate<BoolConfigEntry> entry, final boolean fallback) {
    try {
      final Boolean val = CONFIG.getConfig(entry.get());
      return val != null ? val : fallback;
    } catch(final Throwable ignored) {
      return fallback;
    }
  }

  private static float getFloatConfig(final RegistryDelegate<? extends ConfigEntry<Float>> entry, final float fallback) {
    try {
      final Float val = CONFIG.getConfig(entry.get());
      return val != null ? val : fallback;
    } catch(final Throwable ignored) {
      return fallback;
    }
  }
}
