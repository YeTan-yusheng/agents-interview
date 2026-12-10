import type {
  InterviewCreate,
  InterviewOut,
  InterviewSummaryOut,
  AnswerCreate,
  InterviewStreamEvent,
  ReviewReportOut,
} from "../types/interview.ts";
import { ApiError, request, authHeaders, handleUnauthorized, BASE_URL } from "./client.ts";

export function startInterview(data: InterviewCreate): Promise<InterviewOut> {
  return request<InterviewOut>("/interview", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export function fetchInterview(id: number): Promise<InterviewOut> {
  return request<InterviewOut>(`/interview/${id}`);
}

export function listInterviews(limit = 20, offset = 0): Promise<InterviewSummaryOut[]> {
  return request<InterviewSummaryOut[]>(`/interview?limit=${limit}&offset=${offset}`);
}

export function finishInterview(id: number): Promise<InterviewOut> {
  return request<InterviewOut>(`/interview/${id}/finish`, {
    method: "POST",
  });
}

export function fetchInterviewReport(id: number): Promise<ReviewReportOut> {
  return request<ReviewReportOut>(`/interview/${id}/report`);
}

export function deleteInterview(id: number): Promise<{ deleted: number }> {
  return request<{ deleted: number }>(`/interview/${id}`, {
    method: "DELETE",
  });
}

async function readSSE(
  resp: Response,
  onEvent: (ev: InterviewStreamEvent) => void,
): Promise<void> {
  if (!resp.ok || !resp.body) {
    if (resp.status === 401) handleUnauthorized(); // 流式路径手动接回全局拦截（登出+跳登录）
    let detail = `请求失败: ${resp.status}`;
    try {
      const body = await resp.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* 响应体不是 JSON 时忽略，用默认提示 */
    }
    throw new ApiError(resp.status, detail);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const parts = buf.split("\n\n"); // 帧以空行分隔
    buf = parts.pop() ?? ""; // 尾段可能不完整，留到下一轮拼
    for (const p of parts) {
      const line = p.trim();
      if (!line.startsWith("data: ")) continue;
      onEvent(JSON.parse(line.slice(6)) as InterviewStreamEvent);
    }
  }
  const tail = buf.trim();
  if (tail.startsWith("data: ")) {
    onEvent(JSON.parse(tail.slice(6)) as InterviewStreamEvent);
  }
}

export async function streamStartInterview(
  data: InterviewCreate,
  onEvent: (ev: InterviewStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const resp = await fetch(`${BASE_URL}/interview/start`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
    },
    body: JSON.stringify(data),
    signal,
  });
  await readSSE(resp, onEvent);
}

export async function streamAnswer(
  interviewId: number,
  content: string,
  onEvent: (ev: InterviewStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const resp = await fetch(`${BASE_URL}/interview/${interviewId}/answer`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
    },
    body: JSON.stringify({ content } satisfies AnswerCreate),
    signal,
  });
  await readSSE(resp, onEvent);
}

export async function extractMaterial(file: File): Promise<{ text: string; chars: number }> {
  const fd = new FormData();
  fd.append("file", file);
  const resp = await fetch(`${BASE_URL}/material/extract`, {
    method: "POST",
    headers: { ...authHeaders() },
    body: fd,
  });
  if (!resp.ok) {
    if (resp.status === 401) handleUnauthorized();
    let detail = `文件解析失败 (${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* 响应体可能是 nginx HTML 413 */
    }
    throw new ApiError(resp.status, detail);
  }
  return resp.json() as Promise<{ text: string; chars: number }>;
}
