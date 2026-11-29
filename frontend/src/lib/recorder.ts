import { encodeWav, resample, SPEECH_RATE, toMono } from "@/lib/wav";

/**
 * Push-to-talk recording for server speech (Sarvam). The browser records in its
 * own format; on stop the recording is decoded and turned into 16 kHz mono WAV,
 * which every speech service accepts. The audio stays in memory and is only
 * sent to this app's own server (POST /api/speech/stt).
 */
export type RecordError = "denied" | "no_mic" | "unsupported" | "empty";

export interface Recording {
  /** Stop and get the WAV. Rejects with a RecordError. */
  stop: () => Promise<{ wav: Blob; ms: number }>;
  /** Stop and throw the audio away. */
  cancel: () => void;
}

export const canRecord = (): boolean =>
  typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined" && window.isSecureContext;

export async function startRecording(): Promise<Recording> {
  if (!canRecord()) throw "unsupported" as RecordError;
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    const name = err instanceof DOMException ? err.name : "";
    throw (name === "NotAllowedError" || name === "SecurityError" ? "denied" : "no_mic") as RecordError;
  }
  const chunks: Blob[] = [];
  const rec = new MediaRecorder(stream);
  rec.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
  const started = performance.now();
  rec.start();
  const release = () => stream.getTracks().forEach((t) => t.stop());

  return {
    cancel: () => {
      rec.onstop = null;
      if (rec.state !== "inactive") rec.stop();
      release();
    },
    stop: () =>
      new Promise((resolve, reject) => {
        rec.onstop = async () => {
          release();
          const ms = Math.round(performance.now() - started);
          try {
            const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
            if (blob.size === 0) throw "empty" as RecordError;
            const ctx = new AudioContext();
            const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
            void ctx.close();
            const channels = Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i));
            const samples = resample(toMono(channels), audio.sampleRate, SPEECH_RATE);
            if (samples.length < SPEECH_RATE / 10) throw "empty" as RecordError; // under 0.1 s
            resolve({ wav: new Blob([encodeWav(samples)], { type: "audio/wav" }), ms });
          } catch (err) {
            reject(typeof err === "string" ? err : ("empty" as RecordError));
          }
        };
        if (rec.state !== "inactive") rec.stop();
      }),
  };
}
