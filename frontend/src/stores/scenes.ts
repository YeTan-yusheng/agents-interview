import { defineStore } from "pinia";
import { ref } from "vue";
import { fetchScenes } from "../api/scenes";
import type { Difficulty, SceneOption } from "../types/scene";

const FALLBACK_SCENES: SceneOption[] = [
  {
    key: "job",
    label: "求职面试",
    short: "求职",
    tagline: "三轮拟真：HR 面 → 技术面 → 总监终面",
    candidate_noun: "候选人",
    rounds: ["hr", "tech", "final"],
    round_labels: { hr: "HR 面", tech: "技术面", final: "总监终面" },
    round_avatars: { hr: "HR", tech: "技", final: "总" },
    round_role_names: { hr: "HR 面试官", tech: "技术面试官", final: "部门总监" },
    dimensions: {
      hr: ["沟通表达", "求职动机", "文化匹配", "稳定性"],
      tech: ["技术深度", "项目经验", "架构思维", "解决问题"],
      final: ["战略视野", "领导力", "业务理解", "价值观"],
    },
    materials: {
      target: { label: "目标公司", placeholder: "例如：字节跳动", hint: "用于联网调研业务与文化" },
      position: { label: "目标岗位", placeholder: "例如：Python 后端工程师", hint: "选填" },
      spec: { label: "职位描述 JD", placeholder: "粘贴完整 JD……", hint: "" },
      profile: { label: "个人简历", placeholder: "粘贴简历全文……", hint: "" },
    },
    report_labels: { target: "目标公司", position: "目标岗位" },
  },
  {
    key: "kaoyan",
    label: "考研复试",
    short: "考研",
    tagline: "三轮拟真：英语口语 → 专业综合 → 综合面试",
    candidate_noun: "考生",
    rounds: ["english", "major", "comprehensive"],
    round_labels: { english: "英语口语", major: "专业综合", comprehensive: "综合面试" },
    round_avatars: { english: "英", major: "专", comprehensive: "综" },
    round_role_names: {
      english: "外语测试老师",
      major: "专业课老师",
      comprehensive: "综合面试考官",
    },
    dimensions: {
      english: ["英语表达", "听力理解", "专业英语", "应答流畅"],
      major: ["专业基础", "知识广度", "学术思维", "逻辑表达"],
      comprehensive: ["个人情况", "院校了解", "专业认知", "表达与应变"],
    },
    materials: {
      target: { label: "报考院校", placeholder: "例如：浙江大学", hint: "用于调研复试风格与学科优势" },
      position: { label: "报考专业", placeholder: "例如：计算机科学与技术", hint: "选填" },
      spec: { label: "专业方向与复试要求", placeholder: "粘贴复试科目与研究方向……", hint: "" },
      profile: { label: "个人陈述", placeholder: "粘贴个人陈述……", hint: "" },
    },
    report_labels: { target: "报考院校", position: "报考专业" },
  },
];

export const DIFFICULTY_OPTIONS: { value: Difficulty; label: string; desc: string }[] = [
  { value: "relaxed", label: "轻松", desc: "友好引导，适度追问" },
  { value: "standard", label: "标准", desc: "贴近真实，追问有度" },
  { value: "intense", label: "高压", desc: "深挖细节，持续施压" },
];

export const useScenesStore = defineStore("scenes", () => {
  const scenes = ref<SceneOption[]>(FALLBACK_SCENES);
  const loaded = ref(false);

  async function ensureLoaded(): Promise<void> {
    if (loaded.value) return;
    try {
      const resp = await fetchScenes();
      if (resp.scenes?.length) {
        scenes.value = resp.scenes;
      }
      loaded.value = true;
    } catch {
      /* 离线兜底使用 FALLBACK_SCENES */
    }
  }

  function sceneOf(key?: string): SceneOption {
    return scenes.value.find((s) => s.key === key) ?? scenes.value[0];
  }

  function roundLabel(sceneKey: string | undefined, roundKey: string | undefined): string {
    const sc = sceneOf(sceneKey);
    if (!roundKey) return sc.round_labels[sc.rounds[0]] ?? "";
    return sc.round_labels[roundKey] ?? roundKey;
  }

  function roleName(sceneKey: string | undefined, roundKey: string | undefined): string {
    const sc = sceneOf(sceneKey);
    if (!roundKey) return sc.round_role_names[sc.rounds[0]] ?? "面试官";
    return sc.round_role_names[roundKey] ?? "面试官";
  }

  function difficultyLabel(diff?: string): string {
    return DIFFICULTY_OPTIONS.find((d) => d.value === diff)?.label ?? "标准";
  }

  return {
    scenes,
    loaded,
    ensureLoaded,
    sceneOf,
    roundLabel,
    roleName,
    difficultyLabel,
  };
});
