export type Difficulty = "relaxed" | "standard" | "intense";

export interface MaterialField {
  label: string;
  placeholder: string;
  hint: string;
}

export interface SceneMaterials {
  target: MaterialField;
  position: MaterialField;
  spec: MaterialField;
  profile: MaterialField;
}

export interface SceneOption {
  key: string;
  label: string;
  short: string;
  tagline: string;
  candidate_noun: string;
  rounds: string[];
  round_labels: Record<string, string>;
  round_avatars: Record<string, string>;
  round_role_names: Record<string, string>;
  dimensions: Record<string, string[]>;
  materials: SceneMaterials;
  report_labels: { target: string; position: string };
}

export interface ScenesResponse {
  scenes: SceneOption[];
}
