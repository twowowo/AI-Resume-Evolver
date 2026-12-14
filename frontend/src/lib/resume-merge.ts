/**
 * 简历章节合并 —— 以原文为底座，只替换 Agent 打过补丁的章节，
 * 未修改的章节（获奖情况、自我评价等）原样保留。
 */

export const SECTION_ORDER = ["basic", "skills", "projects", "campus"] as const;

export const SECTION_LABELS: Record<string, string> = {
  basic: "个人基础信息",
  skills: "技能特长",
  projects: "项目经历",
  campus: "校园经历",
};

/** 补丁 section 枚举 → 原文中可能出现的二级标题别名 */
const SECTION_ALIASES: Record<string, string[]> = {
  basic: ["个人基础信息", "基本信息", "个人信息", "联系方式", "个人资料"],
  skills: ["技能特长", "核心技术栈", "核心技能", "专业技能", "技术栈", "技能"],
  projects: ["项目经历", "项目经验", "实习经历", "工作经历"],
  campus: ["校园经历", "校园活动", "社团经历"],
};

function normalizeTitle(title: string): string {
  return title
    .replace(/^\s*#{1,6}\s*/, "")
    .replace(/\*\*/g, "")
    .replace(/[：:]\s*$/, "")
    .trim();
}

interface ParsedSection {
  heading: string;
  title: string;
  body: string;
}

function splitH2Sections(markdown: string): { preamble: string; sections: ParsedSection[] } {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const preamble: string[] = [];
  const sections: ParsedSection[] = [];
  let current: ParsedSection | null = null;

  for (const line of lines) {
    const match = /^##\s+(.+?)\s*$/.exec(line);
    if (match) {
      current = { heading: line.trimEnd(), title: normalizeTitle(match[1]), body: "" };
      sections.push(current);
    } else if (current) {
      current.body += (current.body ? "\n" : "") + line;
    } else {
      preamble.push(line);
    }
  }

  return { preamble: preamble.join("\n").trim(), sections };
}

/**
 * 合并简历 Markdown。
 *
 * @param base     原文底座（可以是上一次合并后的全文，重复应用同一补丁结果不变）
 * @param sections 补丁章节，key 为 basic/skills/projects/campus，value 为章节正文
 */
export function mergeResumeMarkdown(base: string, sections: Record<string, string>): string {
  const patches: Record<string, string> = {};
  for (const [key, value] of Object.entries(sections)) {
    if (value && value.trim()) patches[key] = value.trim();
  }
  if (Object.keys(patches).length === 0) return base;

  const { preamble, sections: parsed } = splitH2Sections(base || "");
  const applied = new Set<string>();
  const output: string[] = [];

  for (const section of parsed) {
    let matchedKey: string | null = null;
    for (const key of Object.keys(patches)) {
      if (applied.has(key)) continue;
      if (SECTION_ALIASES[key]?.includes(section.title)) {
        matchedKey = key;
        break;
      }
    }

    if (matchedKey) {
      applied.add(matchedKey);
      const content = patches[matchedKey];
      // 补丁自带二级标题时原样替换，否则沿用原文标题
      output.push(/^##\s+/.test(content) ? content : `${section.heading}\n${content}`);
    } else {
      output.push(
        section.body.trim()
          ? `${section.heading}\n${section.body.trim()}`
          : section.heading
      );
    }
  }

  // 原文中找不到对应章节的补丁 → 按固定顺序追加到末尾
  for (const key of SECTION_ORDER) {
    if (!patches[key] || applied.has(key)) continue;
    const label = SECTION_LABELS[key] ?? key;
    output.push(`## ${label}\n${patches[key]}`);
  }

  return [preamble, ...output].filter(Boolean).join("\n\n");
}
