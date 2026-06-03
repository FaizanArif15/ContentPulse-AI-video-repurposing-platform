import type { AnalysisEvent, AnalysisPayload, AnalysisSectionKey, Clip, RenderedClip } from "../types";

export type OutputSection = {
  key: AnalysisSectionKey;
  label: string;
  targetPlatform: string;
  defaultMinSeconds: number;
  defaultMaxSeconds: number;
};

export type EpisodeContextForm = {
  guest_name: string;
  guest_role: string;
  guest_company: string;
  icp: string;
  hot_topic: string;
  episode_plan: string;
};

export const outputSections: OutputSection[] = [
  { key: "tiktok", label: "TikTok", targetPlatform: "tiktok", defaultMinSeconds: 30, defaultMaxSeconds: 60 },
  {
    key: "instagram_reels",
    label: "Reels",
    targetPlatform: "instagram_reels",
    defaultMinSeconds: 30,
    defaultMaxSeconds: 75
  },
  {
    key: "youtube_shorts",
    label: "YouTube Shorts",
    targetPlatform: "youtube_shorts",
    defaultMinSeconds: 30,
    defaultMaxSeconds: 90
  },
  { key: "linkedin", label: "LinkedIn", targetPlatform: "linkedin", defaultMinSeconds: 45, defaultMaxSeconds: 120 },
  { key: "highlights", label: "Highlights", targetPlatform: "highlights", defaultMinSeconds: 180, defaultMaxSeconds: 360 }
];

export const renderOptions = [
  ["video", "Video"],
  ["audio", "Audio"]
];

export const statusFilterOptions = [
  { value: "", label: "All statuses" },
  { value: "recommended", label: "Recommended" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" }
];

export const stubbedDashboardStats = [
  { key: "tiktok", label: "TikTok", value: 48 },
  { key: "instagram_reels", label: "Reels", value: 36 },
  { key: "youtube_shorts", label: "YouTube Shorts", value: 52 },
  { key: "linkedin", label: "LinkedIn", value: 24 },
  { key: "highlights", label: "Highlights", value: 17 }
];

export const DOCUMENT_ACCEPT = ".pdf,.docx,.txt,.md,.csv,.vtt,.srt";
export const TRANSCRIPT_ACCEPT = ".txt,.md,.vtt,.srt,.csv,.pdf,.docx,.mp3,.mp4,.mpeg,.mpga,.m4a,.wav,.webm,audio/*,video/mp4,video/webm";
export const DEFAULT_SECTION_COUNT = 3;

export const emptyContext: EpisodeContextForm = {
  guest_name: "",
  guest_role: "",
  guest_company: "",
  icp: "",
  hot_topic: "",
  episode_plan: ""
};

export function defaultAnalysisSections(): AnalysisPayload["sections"] {
  return {
    tiktok: defaultAnalysisSection("tiktok", false),
    instagram_reels: defaultAnalysisSection("instagram_reels", false),
    youtube_shorts: defaultAnalysisSection("youtube_shorts", false),
    linkedin: defaultAnalysisSection("linkedin", false),
    highlights: defaultAnalysisSection("highlights", false)
  };
}

export function defaultAnalysisSection(sectionKey: AnalysisSectionKey, enabled: boolean) {
  const section = outputSections.find((item) => item.key === sectionKey)!;
  return {
    enabled,
    target_count: DEFAULT_SECTION_COUNT,
    duration_min_seconds: section.defaultMinSeconds,
    duration_max_seconds: section.defaultMaxSeconds
  };
}

export function renderTypeLabel(renderType: string) {
  return renderType === "audio" ? "Audio" : "Video";
}

export function sectionLabel(targetPlatform: string) {
  return outputSections.find((section) => section.targetPlatform === targetPlatform)?.label ?? targetPlatform.replace(/_/g, " ");
}

export function clipLabel(clip: Clip) {
  return sectionLabel(clip.target_platform);
}

export function showRenderedClip(rendered: RenderedClip) {
  if (rendered.status !== "failed") return true;
  const error = rendered.error?.toLowerCase() ?? "";
  return !(error.includes("no such file or directory") && error.includes("ffmpeg"));
}

export function formatDurationRange(minSeconds: number | null, maxSeconds: number | null) {
  if (minSeconds === null || maxSeconds === null) {
    return "Default";
  }
  if (minSeconds >= 60 && minSeconds % 60 === 0 && maxSeconds % 60 === 0) {
    return `${minSeconds / 60}-${maxSeconds / 60}m`;
  }
  return `${minSeconds}-${maxSeconds}s`;
}

export function formatTime(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const sec = Math.floor(seconds % 60);
  return `${minutes}:${sec.toString().padStart(2, "0")}`;
}

export function analysisEventProgress(event: AnalysisEvent) {
  return typeof event.progress === "number" ? clampProgress(event.progress) : 0;
}

export function isTerminalAnalysisEvent(event: AnalysisEvent) {
  return event.level === "error" || event.event_type.endsWith(".completed");
}

function clampProgress(progress: number) {
  return Math.min(100, Math.max(0, Math.round(progress)));
}
