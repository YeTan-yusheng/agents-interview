import type { Difficulty } from "./scene";

export interface MessageOut {
  id: number;
  role: string; // "interviewer" | "candidate"
  content: string;
  round: string;
  is_followup: boolean;
  probe_focus: string;
  created_at: string;
}

export interface ScoreDimensionOut {
  dimension: string;
  score: number;
  comment: string;
}

export interface QuestionScoreOut {
  index: number;
  round: string;
  question: string;
  answer: string;
  summary: string;
  dimensions: ScoreDimensionOut[];
}

export interface RoundScoreOut {
  round: string;
  dimensions: ScoreDimensionOut[];
  summary: string;
}

export interface ReviewReportOut {
  total_score: number;
  radar: Record<string, number>;
  round_summaries: RoundScoreOut[];
  improvement_plan: string[];
  markdown: string;
  company: string;
  position: string;
  scene: string;
  difficulty: Difficulty;
  rounds_done: string[];
  is_early_exit: boolean;
  generated_at: string;
  answer_count: number;
  highlights: string[];
  weaknesses: string[];
  question_scores: QuestionScoreOut[];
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
  has_report: boolean;
}

export interface InterviewOut extends InterviewSummaryOut {
  messages: MessageOut[];
  question_scores: QuestionScoreOut[];
  report: ReviewReportOut | null;
}

export interface InterviewCreate {
  topic?: string;
  scene: string;
  company: string;
  position?: string;
  jd_text?: string;
  resume_text?: string;
  difficulty: Difficulty;
  rounds: string[];
}

export interface AnswerCreate {
  content: string;
}

export type InterviewStreamEvent =
  | { type: "session"; interview_id: number }
  | { type: "progress"; stage: string; label: string; state: "start" | "done" }
  | { type: "token"; content: string }        // 面试官台词逐字增量
  | { type: "end"; interview: InterviewOut }  // 收尾：全量状态（含总评）
  | { type: "error"; message: string };       // 流内错误（HTTP 已 200）
