import { ApiError, authHeaders, BASE_URL, handleUnauthorized } from "./client";

export async function fetchSpeechStatus(): Promise<{ enabled: boolean }> {
  try {
    const resp = await fetch(`${BASE_URL}/speech/status`);
    if (!resp.ok) return { enabled: false };
    return (await resp.json()) as { enabled: boolean };
  } catch {
    return { enabled: false };
  }
}

export async function transcribeAudio(
  blob: Blob,
  filename = "answer.webm",
): Promise<{ text: string }> {
  const fd = new FormData();
  fd.append("file", blob, filename);
  const resp = await fetch(`${BASE_URL}/speech/transcribe`, {
    method: "POST",
    headers: { ...authHeaders() },
    body: fd,
  });
  if (!resp.ok) {
    if (resp.status === 401) handleUnauthorized();
    let detail = `语音识别失败 (${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* 忽略非 JSON 响应 */
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as { text: string };
}

export async function synthesizeSpeech(
  text: string,
  scene?: string,
  round?: string,
): Promise<Blob> {
  const resp = await fetch(`${BASE_URL}/speech/synthesize`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
    },
    body: JSON.stringify({ text, scene, round }),
  });
  if (!resp.ok) {
    if (resp.status === 401) handleUnauthorized();
    let detail = `语音合成失败 (${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* 忽略 */
    }
    throw new ApiError(resp.status, detail);
  }
  return resp.blob();
}
