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

import java.nio.file.Path;
import java.util.List;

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
  private static final Logger LOGGER = LogManager.getFormatterLogger(LodAiVoiceMod.class);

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
    LOGGER.info("Legend of Dragoon AI Voice Mod initialized (%d index keys from %s)", voiceIndex.size(), voicesRoot.toAbsolutePath());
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
