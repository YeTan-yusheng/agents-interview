import type { Difficulty } from "./scene";

export interface MessageOut {
  id: number;
  role: string; // "interviewer" | "candidate"
  content: string;
  created_at: string;
}

export interface InterviewSummaryOut {
  id: number;
  topic: string;
  scene: string;
  company: string;
  position: string;
  difficulty: Difficulty;
  rounds: string[];
  current_round: string;
  status: string;
  created_at: string;
  evaluation: string | null;
}

export interface InterviewOut extends InterviewSummaryOut {
  messages: MessageOut[];
}

export interface InterviewCreate {
  topic?: string;
  scene: string;
  company: string;
  position?: string;
  difficulty: Difficulty;
  rounds: string[];
}

export interface AnswerCreate {
  content: string;
}

export type InterviewStreamEvent =
  | { type: "token"; content: string }        // 面试官台词逐字增量
  | { type: "end"; interview: InterviewOut }  // 收尾：全量状态（含总评）
  | { type: "error"; message: string };       // 流内错误（HTTP 已 200）
