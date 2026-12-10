import { computed, onBeforeUnmount, ref } from "vue";
import { fetchSpeechStatus, synthesizeSpeech, transcribeAudio } from "../api/speech";

const AUTO_SPEAK_KEY = "interview.auto_speak";
const MAX_SECONDS = 120;
const MIME_CANDIDATES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4",
  "audio/ogg;codecs=opus",
];

function pickMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  for (const m of MIME_CANDIDATES) {
    try {
      if (typeof MediaRecorder.isTypeSupported === "function" && MediaRecorder.isTypeSupported(m)) {
        return m;
      }
    } catch {
      /* 跳过不支持的类型 */
    }
  }
  return "";
}

function readAutoSpeak(): boolean {
  try {
    const v = localStorage.getItem(AUTO_SPEAK_KEY);
    return v === null ? true : v === "1";
  } catch {
    return true;
  }
}

export function useSpeech() {
  const enabled = ref(false);
  const recording = ref(false);
  const transcribing = ref(false);
  const elapsed = ref(0);
  const micError = ref("");

  const autoSpeak = ref(readAutoSpeak());
  const playingIdx = ref(-1);
  const pendingIdx = ref(-1);
  const speaking = ref(false);
  const ttsError = ref("");

  let recorder: MediaRecorder | null = null;
  let stream: MediaStream | null = null;
  let chunks: BlobPart[] = [];
  let timer: ReturnType<typeof setInterval> | null = null;
  let audio: HTMLAudioElement | null = null;
  const ttsCache = new Map<string, string>();

  const mmss = computed(
    () =>
      `${String(Math.floor(elapsed.value / 60)).padStart(2, "0")}:${String(elapsed.value % 60).padStart(2, "0")}`,
  );

  async function probe(): Promise<boolean> {
    const res = await fetchSpeechStatus();
    enabled.value = !!res.enabled;
    return enabled.value;
  }

  function releaseStream() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
  }

  function stopRecording(): Promise<Blob | null> {
    return new Promise((resolve) => {
      if (!recorder || recorder.state === "inactive") {
        releaseStream();
        recording.value = false;
        recorder = null;
        resolve(null);
        return;
      }
      recorder.onstop = () => {
        const type = recorder?.mimeType || "audio/webm";
        const blob = chunks.length ? new Blob(chunks, { type }) : null;
        releaseStream();
        recording.value = false;
        recorder = null;
        resolve(blob);
      };
      recorder.stop();
    });
  }

  async function startRecording(onAutoStop?: (blob: Blob | null) => void): Promise<void> {
    micError.value = "";
    if (!navigator.mediaDevices?.getUserMedia) {
      micError.value = "当前浏览器环境不支持录音（需 HTTPS 或 localhost），请改用文字作答";
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
    } catch (e) {
      const err = e as DOMException;
      micError.value =
        err?.name === "NotAllowedError"
          ? "麦克风权限被拒绝，请在浏览器地址栏允许后重试"
          : `打不开麦克风：${err?.message || "未知错误"}`;
      return;
    }

    chunks = [];
    const mime = pickMime();
    try {
      recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch {
      recorder = new MediaRecorder(stream);
    }
    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size) chunks.push(e.data);
    };
    recorder.start(250);

    recording.value = true;
    elapsed.value = 0;
    timer = setInterval(() => {
      elapsed.value += 1;
      if (elapsed.value >= MAX_SECONDS) {
        void stopRecording().then((blob) => {
          onAutoStop?.(blob);
        });
      }
    }, 1000);
  }

  async function transcribe(blob: Blob | null): Promise<string> {
    if (!blob) return "";
    transcribing.value = true;
    try {
      const data = await transcribeAudio(blob);
      return (data.text || "").trim();
    } finally {
      transcribing.value = false;
    }
  }

  function cancelRecording(): void {
    if (!recorder || recorder.state === "inactive") {
      releaseStream();
      recording.value = false;
      recorder = null;
      chunks = [];
      return;
    }
    recorder.onstop = () => {
      releaseStream();
      recording.value = false;
      recorder = null;
      chunks = [];
    };
    recorder.stop();
  }

  function stopAudio(): void {
    if (audio) {
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      audio.currentTime = 0;
      audio = null;
    }
    playingIdx.value = -1;
  }

  async function speak(text: string, scene: string, round: string, idx = -1): Promise<void> {
    const clean = (text || "").trim();
    if (!enabled.value || !clean) return;
    stopAudio();
    ttsError.value = "";
    speaking.value = true;
    pendingIdx.value = idx;
    try {
      const key = `${scene}::${round}::${clean}`;
      let url = ttsCache.get(key);
      if (!url) {
        const blob = await synthesizeSpeech(clean, scene, round);
        url = URL.createObjectURL(blob);
        ttsCache.set(key, url);
      }
      const player = new Audio(url);
      audio = player;
      player.onended = () => {
        playingIdx.value = -1;
        audio = null;
      };
      player.onerror = () => {
        playingIdx.value = -1;
        audio = null;
        ttsError.value = "音频播放失败，请重试";
      };
      playingIdx.value = idx;
      await player.play();
    } catch (e) {
      playingIdx.value = -1;
      const err = e as Error;
      ttsError.value =
        err?.name === "NotAllowedError"
          ? "浏览器拦截了自动播放，请点击气泡上的朗读按钮"
          : err?.message || "语音合成失败";
    } finally {
      speaking.value = false;
      pendingIdx.value = -1;
    }
  }

  function toggleSpeak(text: string, scene: string, round: string, idx: number): void {
    if (playingIdx.value === idx) {
      stopAudio();
      return;
    }
    void speak(text, scene, round, idx);
  }

  function toggleAutoSpeak(): boolean {
    autoSpeak.value = !autoSpeak.value;
    try {
      localStorage.setItem(AUTO_SPEAK_KEY, autoSpeak.value ? "1" : "0");
    } catch {
      /* 忽略 */
    }
    if (!autoSpeak.value) stopAudio();
    return autoSpeak.value;
  }

  onBeforeUnmount(() => {
    releaseStream();
    stopAudio();
    ttsCache.forEach((url) => URL.revokeObjectURL(url));
    ttsCache.clear();
  });

  return {
    enabled,
    recording,
    transcribing,
    elapsed,
    mmss,
    micError,
    autoSpeak,
    playingIdx,
    pendingIdx,
    speaking,
    ttsError,
    probe,
    startRecording,
    stopRecording,
    transcribe,
    cancelRecording,
    speak,
    stopAudio,
    toggleSpeak,
    toggleAutoSpeak,
  };
}
