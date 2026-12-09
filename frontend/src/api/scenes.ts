import { request } from "./client";
import type { ScenesResponse } from "../types/scene";

export function fetchScenes(): Promise<ScenesResponse> {
  return request<ScenesResponse>("/scenes");
}
