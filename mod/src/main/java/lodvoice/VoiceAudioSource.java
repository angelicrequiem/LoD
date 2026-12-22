package lodvoice;

import legend.core.audio.AudioSource;
import legend.game.modding.coremod.CoreMod;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;
import org.bytedeco.ffmpeg.global.avutil;
import org.bytedeco.javacv.FFmpegFrameGrabber;
import org.bytedeco.javacv.Frame;

import java.nio.Buffer;
import java.nio.FloatBuffer;
import java.nio.ShortBuffer;
import java.nio.file.Path;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicLong;

import static legend.core.GameEngine.AUDIO_THREAD;
import static legend.core.GameEngine.CONFIG;
import static org.lwjgl.openal.AL10.AL_FORMAT_MONO16;
import static org.lwjgl.openal.AL10.AL_FORMAT_STEREO16;

/**
 * Native Severed Chains AudioSource for AI Voice playback.
 *
 * - Decodes MP3/WAV asynchronously via bundled FFmpegFrameGrabber (zero UI frame drops).
 * - Streams 10 ms PCM chunks through OpenAL buffers on GameEngine.AUDIO_THREAD.
 * - Click-free 35 ms fade-out on page advance or textbox close.
 * - Smooth BGM ducking while a character is speaking.
 */
public final class VoiceAudioSource extends AudioSource {
  private static final Logger LOGGER = LogManager.getFormatterLogger(VoiceAudioSource.class);
  private static final int CHUNK_MS = 10;
  private static final int FADE_OUT_MS = 35;

  private final Object playbackLock = new Object();
  private final ExecutorService decodePool = Executors.newSingleThreadExecutor(r -> {
    final Thread t = new Thread(r, "LOD_VOICE_DECODER");
    t.setDaemon(true);
    return t;
  });
  private final AtomicLong generation = new AtomicLong(0);

  private short[] samples;
  private int sampleRate = 24000;
  private int channels = 1;
  private int format = AL_FORMAT_MONO16;
  private int cursor = 0;

  private boolean fadingOut = false;
  private int fadeRemaining = 0;
  private int fadeTotal = 1;

  private volatile float voiceVolume = 1.0f;
  private volatile float bgmDuckFactor = 0.55f;
  private volatile boolean loudnessNormalize = true;
  private volatile boolean voiceCurrentlyPlaying = false;
  private volatile Path lastPlayedClip = null;
  private float currentBgmScale = 1.0f;
  private long lastDuckNanos = 0L;
  private short[] chunkBuf = new short[0];

  public VoiceAudioSource() {
    super(8);
  }

  public void setVoiceVolume(final float volume) {
    this.voiceVolume = Math.max(0.0f, Math.min(2.0f, volume));
  }

  public void setBgmDuckFactor(final float duckFactor) {
    this.bgmDuckFactor = Math.max(0.1f, Math.min(1.0f, duckFactor));
  }

  public void setLoudnessNormalize(final boolean enabled) {
    this.loudnessNormalize = enabled;
  }

  public boolean isVoicePlaying() {
    return this.voiceCurrentlyPlaying;
  }

  public void replayLastClip() {
    final Path clip = this.lastPlayedClip;
    if(clip != null) {
      this.playFileAsync(clip);
    }
  }

  public void playFileAsync(final Path audioFile) {
    this.lastPlayedClip = audioFile;
    final long gen = this.generation.incrementAndGet();
    final boolean normalize = this.loudnessNormalize;
    this.fadeOutInternal();

    this.decodePool.submit(() -> {
      if(this.generation.get() != gen) {
        return;
      }
      try {
        final DecodedClip clip = decodeAudioFile(audioFile, normalize);
        if(clip == null || clip.samples.length == 0 || this.generation.get() != gen) {
          return;
        }
        synchronized(this.playbackLock) {
          if(this.generation.get() != gen) {
            return;
          }
          this.samples = clip.samples;
          this.sampleRate = clip.sampleRate;
          this.channels = clip.channels;
          this.format = clip.channels == 2 ? AL_FORMAT_STEREO16 : AL_FORMAT_MONO16;
          this.cursor = 0;
          this.fadingOut = false;
          this.fadeRemaining = 0;
          this.voiceCurrentlyPlaying = true;
          this.setActive(true);
        }
      } catch(final Throwable t) {
        LOGGER.warn("Failed to decode voice clip %s: %s", audioFile, t.getMessage());
      }
    });
  }

  public void fadeOutNow() {
    this.generation.incrementAndGet();
    this.fadeOutInternal();
  }

  private void fadeOutInternal() {
    synchronized(this.playbackLock) {
      if(!this.isActive() || this.samples == null) {
        this.voiceCurrentlyPlaying = false;
        return;
      }
      if(!this.fadingOut) {
        this.fadingOut = true;
        this.fadeTotal = Math.max(1, (this.sampleRate * FADE_OUT_MS / 1000) * this.channels);
        this.fadeRemaining = this.fadeTotal;
      }
    }
  }

  /** Called every render frame to smoothly duck/restore Severed Chains BGM volume (frame-rate independent). */
  public void updateBgmDucking() {
    final long now = System.nanoTime();
    final float dtSec = this.lastDuckNanos == 0L
      ? (1.0f / 60.0f)
      : Math.max(0.001f, Math.min(0.1f, (now - this.lastDuckNanos) * 1.0e-9f));
    this.lastDuckNanos = now;

    final float targetScale = this.voiceCurrentlyPlaying ? this.bgmDuckFactor : 1.0f;
    // Duck down rapidly (~4.8/s ≈ 0.08 per 60 FPS frame), restore smoothly (~2.4/s ≈ 0.04 per 60 FPS frame)
    final float ratePerSec = targetScale < this.currentBgmScale ? 4.8f : 2.4f;
    final float step = ratePerSec * dtSec;
    if(Math.abs(targetScale - this.currentBgmScale) <= step) {
      if(this.currentBgmScale != targetScale) {
        this.currentBgmScale = targetScale;
        this.applyBgmVolume();
      }
      return;
    }
    this.currentBgmScale += (targetScale > this.currentBgmScale ? step : -step);
    this.applyBgmVolume();
  }

  private void applyBgmVolume() {
    try {
      final float base = CONFIG.getConfig(CoreMod.MUSIC_VOLUME_CONFIG.get())
        * CONFIG.getConfig(CoreMod.MASTER_VOLUME_CONFIG.get());
      AUDIO_THREAD.setMusicPlayerVolume(base * this.currentBgmScale);
    } catch(final Throwable ignored) {
    }
  }

  @Override
  public void tick() {
    synchronized(this.playbackLock) {
      if(this.samples == null || this.cursor >= this.samples.length) {
        this.samples = null;
        this.voiceCurrentlyPlaying = false;
        this.setActive(false);
        return;
      }

      final int chunkSamples = Math.max(64, (this.sampleRate * CHUNK_MS / 1000) * this.channels);
      final int avail = Math.min(chunkSamples, this.samples.length - this.cursor);
      if(this.chunkBuf.length != avail) {
        this.chunkBuf = new short[avail];
      }
      final short[] out = this.chunkBuf;
      final float masterVol = getMasterVolume();
      final float gain = this.voiceVolume * masterVol;

      for(int i = 0; i < avail; i++) {
        float s = this.samples[this.cursor++] * gain;
        if(this.fadingOut) {
          final float env = Math.max(0.0f, (float)this.fadeRemaining / (float)this.fadeTotal);
          s *= env;
          if(this.fadeRemaining > 0) {
            this.fadeRemaining--;
          }
        }
        if(s > 32767.0f) s = 32767.0f;
        else if(s < -32768.0f) s = -32768.0f;
        out[i] = (short)s;
      }

      this.bufferOutput(this.format, out, this.sampleRate);
      super.tick();

      if(this.cursor >= this.samples.length || (this.fadingOut && this.fadeRemaining <= 0)) {
        this.samples = null;
        this.fadingOut = false;
        this.voiceCurrentlyPlaying = false;
        this.setActive(false);
      }
    }
  }

  private static float getMasterVolume() {
    try {
      return CONFIG.getConfig(CoreMod.MASTER_VOLUME_CONFIG.get());
    } catch(final Throwable ignored) {
      return 1.0f;
    }
  }

  @Override
  protected void destroy() {
    this.generation.incrementAndGet();
    this.decodePool.shutdownNow();
    synchronized(this.playbackLock) {
      this.samples = null;
      this.voiceCurrentlyPlaying = false;
      super.destroy();
    }
  }

  public record DecodedClip(short[] samples, int sampleRate, int channels) { }

  public static DecodedClip decodeAudioFile(final Path file) throws Exception {
    return decodeAudioFile(file, true);
  }

  public static DecodedClip decodeAudioFile(final Path file, final boolean normalizeLoudness) throws Exception {
    try(final FFmpegFrameGrabber grabber = new FFmpegFrameGrabber(file.toFile())) {
      grabber.setSampleFormat(avutil.AV_SAMPLE_FMT_S16);
      grabber.start();
      int sr = grabber.getSampleRate() > 0 ? grabber.getSampleRate() : 24000;
      int ch = grabber.getAudioChannels() >= 2 ? 2 : 1;

      short[] acc = new short[sr * ch * 2];
      int count = 0;

      Frame frame;
      while((frame = grabber.grabSamples()) != null) {
        if(frame.samples == null || frame.samples.length == 0) {
          continue;
        }
        if(frame.sampleRate > 0) sr = frame.sampleRate;
        if(frame.audioChannels > 0) ch = frame.audioChannels >= 2 ? 2 : 1;

        final Buffer buf0 = frame.samples[0];
        if(buf0 instanceof final ShortBuffer sb) {
          final int n = sb.limit();
          if(count + n > acc.length) {
            final short[] grown = new short[Math.max(acc.length * 2, count + n + 4096)];
            System.arraycopy(acc, 0, grown, 0, count);
            acc = grown;
          }
          for(int i = 0; i < n; i++) {
            acc[count++] = sb.get(i);
          }
        } else if(buf0 instanceof final FloatBuffer fb0) {
          final int nFrames = fb0.limit();
          final int outSamples = frame.samples.length >= 2 && ch == 2 ? nFrames * 2 : nFrames;
          if(count + outSamples > acc.length) {
            final short[] grown = new short[Math.max(acc.length * 2, count + outSamples + 4096)];
            System.arraycopy(acc, 0, grown, 0, count);
            acc = grown;
          }
          if(frame.samples.length >= 2 && ch == 2 && frame.samples[1] instanceof final FloatBuffer fb1) {
            for(int i = 0; i < nFrames; i++) {
              acc[count++] = floatToShort(fb0.get(i));
              acc[count++] = floatToShort(fb1.get(i));
            }
          } else {
            for(int i = 0; i < nFrames; i++) {
              acc[count++] = floatToShort(fb0.get(i));
            }
          }
        }
      }
      grabber.stop();

      final short[] trimmed = new short[count];
      System.arraycopy(acc, 0, trimmed, 0, count);
      if(normalizeLoudness && count > 0) {
        normalizeSpeechLoudness(trimmed);
      }
      return new DecodedClip(trimmed, sr, ch);
    }
  }

  /**
   * Active-speech RMS loudness leveling toward -16 dBFS with a transparent soft-knee limiter.
   * Keeps quiet voices (Shana, Rose) and booming voices (Kongol, Fruegel) evenly balanced against BGM/SFX
   * without any lossy MP3 re-encoding.
   */
  public static void normalizeSpeechLoudness(final short[] pcm) {
    final double speechGate = 260.0; // ~ -42 dBFS gate to ignore silence/pauses
    double sumSq = 0.0;
    int activeCount = 0;
    for(final short s : pcm) {
      final double v = Math.abs((double)s);
      if(v >= speechGate) {
        sumSq += v * v;
        activeCount++;
      }
    }
    if(activeCount < 64) {
      return;
    }
    final double rms = Math.sqrt(sumSq / activeCount);
    if(rms < 1.0) {
      return;
    }
    final double targetRms = 5193.0; // -16 dBFS RMS (32767 * 10^(-16/20))
    final double gain = Math.max(0.45, Math.min(2.20, targetRms / rms));
    final double knee = 29490.0; // 0.90 full-scale soft-knee threshold
    final double ceil = 31784.0; // 0.97 ceiling (headroom against clipping)
    final double range = ceil - knee;

    for(int i = 0; i < pcm.length; i++) {
      double x = pcm[i] * gain;
      final double ax = Math.abs(x);
      if(ax > knee) {
        final double excess = (ax - knee) / range;
        final double limited = knee + range * Math.tanh(excess);
        x = x >= 0.0 ? limited : -limited;
      }
      if(x > 32767.0) x = 32767.0;
      else if(x < -32768.0) x = -32768.0;
      pcm[i] = (short)Math.round(x);
    }
  }

  private static short floatToShort(final float v) {
    final float clamped = Math.max(-1.0f, Math.min(1.0f, v));
    return (short)Math.round(clamped * 32767.0f);
  }
}
