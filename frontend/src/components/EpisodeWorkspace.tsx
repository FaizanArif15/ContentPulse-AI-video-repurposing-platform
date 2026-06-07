import { Dispatch, FormEvent, SetStateAction } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Download,
  FileText,
  FileVideo,
  Filter,
  Layers3,
  Loader2,
  Mic2,
  Play,
  Radio,
  Scissors,
  Tags,
  Trash2,
  Upload,
  WandSparkles,
  XCircle,
  ChevronRight,
  Zap
} from "lucide-react";
import { api } from "../lib/api";
import {
  DOCUMENT_ACCEPT,
  TRANSCRIPT_ACCEPT,
  analysisEventProgress,
  clipLabel,
  formatTime,
  outputSections,
  renderOptions,
  renderTypeLabel,
  sectionLabel,
  showRenderedClip,
  statusFilterOptions,
  type EpisodeContextForm,
  type OutputSection
} from "../lib/workspaceConfig";
import type { AnalysisEvent, AnalysisPayload, AnalysisSectionKey, Clip, Episode, KeywordSuggestionResponse } from "../types";
import { ThemedDropdown } from "./ThemedDropdown";

type GroupedOutputSection = OutputSection & { items: Clip[] };

type EpisodeWorkspaceProps = {
  selectedEpisode: Episode;
  selectedEpisodeId: string;
  clips: Clip[];
  selectedClip?: Clip;
  groupedOutputs: GroupedOutputSection[];
  approvedCount: number;
  rejectedCount: number;
  showOutputReview: boolean;
  episodeTitle: string;
  setEpisodeTitle: Dispatch<SetStateAction<string>>;
  contextForm: EpisodeContextForm;
  setContextForm: Dispatch<SetStateAction<EpisodeContextForm>>;
  transcriptText: string;
  setTranscriptText: Dispatch<SetStateAction<string>>;
  transcriptFile: File | null;
  setTranscriptFile: Dispatch<SetStateAction<File | null>>;
  audioAssetFile: File | null;
  setAudioAssetFile: Dispatch<SetStateAction<File | null>>;
  videoAssetFile: File | null;
  setVideoAssetFile: Dispatch<SetStateAction<File | null>>;
  documentFiles: File[];
  setDocumentFiles: Dispatch<SetStateAction<File[]>>;
  documentInputKey: number;
  renderTypes: string[];
  renderError: string;
  sectionFilter: string;
  setSectionFilter: Dispatch<SetStateAction<string>>;
  statusFilter: string;
  setStatusFilter: Dispatch<SetStateAction<string>>;
  analysis: AnalysisPayload;
  setAnalysis: Dispatch<SetStateAction<AnalysisPayload>>;
  busy: string;
  canAnalyze: boolean;
  hasAnyContent: boolean;
  isTranscribing: boolean;
  canUploadTranscript: boolean;
  canUploadDocuments: boolean;
  hasMediaAsset: boolean;
  visibleAnalysisEvent: AnalysisEvent | null;
  sectionEvents: Record<string, AnalysisEvent>;
  transcriptionEvent: AnalysisEvent | null;
  transcriptionAssetType: "audio" | "video" | null;
  keywordSuggestions: KeywordSuggestionResponse | null;
  keywordError: string;
  openEpisodeDetails: () => void;
  exportEpisode: () => void;
  saveContext: (event: FormEvent<HTMLFormElement>) => void;
  uploadAsset: (event: FormEvent<HTMLFormElement>, assetType: "audio" | "video") => void;
  uploadDocuments: (event: FormEvent<HTMLFormElement>) => void;
  uploadTranscript: (event: FormEvent<HTMLFormElement>) => void;
  autoUploadAsset: (file: File, assetType: "audio" | "video") => void;
  autoUploadDocuments: (files: File[]) => void;
  autoUploadTranscript: (file: File | null, text: string) => void;
  audioUploadState: "idle" | "uploading" | "done" | "error";
  videoUploadState: "idle" | "uploading" | "done" | "error";
  docsUploadState: "idle" | "uploading" | "done" | "error";
  transcriptUploadState: "idle" | "uploading" | "done" | "error";
  setAudioUploadState: (s: "idle" | "uploading" | "done" | "error") => void;
  setVideoUploadState: (s: "idle" | "uploading" | "done" | "error") => void;
  setDocsUploadState: (s: "idle" | "uploading" | "done" | "error") => void;
  setTranscriptUploadState: (s: "idle" | "uploading" | "done" | "error") => void;
  setDocumentInputKey: (fn: (k: number) => number) => void;
  existingAssets: { id: string; asset_type: string; filename: string }[];
  deleteAsset: (assetId: string) => void;
  updateSectionEnabled: (section: AnalysisSectionKey, enabled: boolean) => void;
  updateSectionCount: (section: AnalysisSectionKey, value: number) => void;
  updateSectionDuration: (
    section: AnalysisSectionKey,
    field: "duration_min_seconds" | "duration_max_seconds",
    value: number | null
  ) => void;
  updateRenderType: (renderType: string, enabled: boolean) => void;
  analyzeEpisode: () => void;
  setSelectedClipId: (clipId: string) => void;
  setClipStatus: (clip: Clip, status: string) => void;
  suggestKeywords: (clip: Clip) => void;
  deleteOutput: (clip: Clip) => void;
  renderClip: (clip: Clip) => void;
};

const platformColors: Record<string, string> = {
  tiktok: "#FF0050",
  instagram_reels: "#E1306C",
  youtube_shorts: "#FF0000",
  linkedin: "#2563EB",
  highlights: "#7C3DF2"
};

const platformGradients: Record<string, string> = {
  tiktok: "linear-gradient(135deg, #24f1e7, #FF0050)",
  instagram_reels: "linear-gradient(135deg, #ff5ea8, #7c3df2)",
  youtube_shorts: "linear-gradient(135deg, #ff4d4d, #7c3df2)",
  linkedin: "linear-gradient(135deg, #2563eb, #12b4d8)",
  highlights: "linear-gradient(135deg, #7c3df2, #d8f59a)"
};

type UploadState = "idle" | "uploading" | "done" | "error";

function UploadStatus({ state, onReplace }: { state: UploadState; onReplace?: () => void }) {
  if (state === "idle") return null;
  return (
    <div className={`upload-state upload-state-${state}`}>
      {state === "uploading" && <><Loader2 size={13} className="spin" /> Uploading…</>}
      {state === "done" && <><CheckCircle2 size={13} /> Uploaded{onReplace && <button type="button" className="upload-replace-btn" onClick={onReplace}>Replace</button>}</>}
      {state === "error" && <><XCircle size={13} /> Upload failed — try again</>}
    </div>
  );
}

function StatusPill({ status }: { status: string }) {
  const map: Record<string, string> = {
    recommended: "pill-recommended",
    approved: "pill-approved",
    rejected: "pill-rejected"
  };
  return <span className={`status-pill ${map[status] ?? "pill-default"}`}>{status}</span>;
}

type FilePickerProps = {
  id: string;
  accept: string;
  ariaLabel: string;
  selectedText: string;
  emptyText: string;
  actionText: string;
  multiple?: boolean;
  onFilesSelected: (files: FileList | null) => void;
};

function FilePicker({
  id,
  accept,
  ariaLabel,
  selectedText,
  emptyText,
  actionText,
  multiple,
  onFilesSelected
}: FilePickerProps) {
  const hasSelection = Boolean(selectedText);

  return (
    <div className={`file-picker ${hasSelection ? "has-selection" : ""}`}>
      <input
        id={id}
        className="file-picker-input"
        type="file"
        accept={accept}
        aria-label={ariaLabel}
        multiple={multiple}
        onChange={(e) => onFilesSelected(e.currentTarget.files)}
      />
      <label className="file-picker-label" htmlFor={id}>
        <span className="file-picker-icon">
          <Upload size={16} />
        </span>
        <span className="file-picker-copy">
          <span>{hasSelection ? selectedText : emptyText}</span>
          <small>{actionText}</small>
        </span>
      </label>
    </div>
  );
}

function documentSelectionLabel(files: File[]) {
  if (files.length === 0) return "";
  if (files.length === 1) return files[0].name;
  return `${files.length} documents selected`;
}

export function EpisodeWorkspace({
  selectedEpisode,
  selectedEpisodeId,
  clips,
  selectedClip,
  groupedOutputs,
  approvedCount,
  rejectedCount,
  showOutputReview,
  episodeTitle,
  setEpisodeTitle,
  contextForm,
  setContextForm,
  transcriptText,
  setTranscriptText,
  transcriptFile,
  setTranscriptFile,
  audioAssetFile,
  setAudioAssetFile,
  videoAssetFile,
  setVideoAssetFile,
  documentFiles,
  setDocumentFiles,
  documentInputKey,
  renderTypes,
  renderError,
  sectionFilter,
  setSectionFilter,
  statusFilter,
  setStatusFilter,
  analysis,
  setAnalysis,
  busy,
  canAnalyze,
  hasAnyContent,
  isTranscribing,
  canUploadTranscript,
  canUploadDocuments,
  hasMediaAsset,
  visibleAnalysisEvent,
  sectionEvents,
  transcriptionEvent,
  transcriptionAssetType,
  keywordSuggestions,
  keywordError,
  openEpisodeDetails,
  exportEpisode,
  saveContext,
  uploadAsset,
  uploadDocuments,
  uploadTranscript,
  autoUploadAsset,
  autoUploadDocuments,
  autoUploadTranscript,
  audioUploadState,
  videoUploadState,
  docsUploadState,
  transcriptUploadState,
  setAudioUploadState,
  setVideoUploadState,
  setDocsUploadState,
  setTranscriptUploadState,
  setDocumentInputKey,
  existingAssets,
  deleteAsset,
  updateSectionEnabled,
  updateSectionCount,
  updateSectionDuration,
  updateRenderType,
  analyzeEpisode,
  setSelectedClipId,
  setClipStatus,
  suggestKeywords,
  deleteOutput,
  renderClip
}: EpisodeWorkspaceProps) {
  const isAnalyzing = visibleAnalysisEvent !== null && visibleAnalysisEvent.level !== "error" && !visibleAnalysisEvent.event_type.endsWith(".completed");

  // Sections where WhisperX transcript is too short relative to min or max seconds.
  // Computed from episode data — visible immediately on load, no SSE needed.
  const whisperxDuration = selectedEpisode.whisperx_duration_seconds ?? null;
  type SectionDurationWarning = {
    key: AnalysisSectionKey;
    label: string;
    minSeconds: number;
    maxSeconds: number;
    kind: "below_min" | "below_max";
  };
  const shortWhisperxSections: SectionDurationWarning[] = whisperxDuration !== null
    ? (outputSections.reduce<SectionDurationWarning[]>((acc, s) => {
        const sec = analysis.sections[s.key];
        if (!sec.enabled) return acc;
        const minSeconds = sec.duration_min_seconds ?? s.defaultMinSeconds;
        const maxSeconds = sec.duration_max_seconds ?? s.defaultMaxSeconds;
        if (whisperxDuration < minSeconds) {
          acc.push({ key: s.key, label: s.label, minSeconds, maxSeconds, kind: "below_min" });
        } else if (whisperxDuration < maxSeconds) {
          acc.push({ key: s.key, label: s.label, minSeconds, maxSeconds, kind: "below_max" });
        }
        return acc;
      }, []))
    : [];

  // ─── TOPBAR (shared across all phases) ───────────────────────────────────
  const topbar = (
    <header className="topbar">
      <div className="topbar-copy">
        <span className="eyebrow">
          <Radio size={14} />
          Review Operations
        </span>
        <input
          className="topbar-title-input"
          value={episodeTitle}
          onChange={(e) => setEpisodeTitle(e.target.value)}
          aria-label="Episode title"
          placeholder="Untitled episode"
        />
        {selectedEpisode.context?.guest_name && (
          <p>{selectedEpisode.context.guest_name}</p>
        )}
      </div>

      {showOutputReview && (
        <div className="topbar-metrics">
          <div className="topbar-metric">
            <span>{clips.length}</span>
            <small>Total</small>
          </div>
          <div className="topbar-metric approved">
            <span>{approvedCount}</span>
            <small>Approved</small>
          </div>
          <div className="topbar-metric rejected">
            <span>{rejectedCount}</span>
            <small>Rejected</small>
          </div>
        </div>
      )}

      <div className="topbar-actions">
        <button
          className="ghost icon-button"
          onClick={openEpisodeDetails}
          disabled={!selectedEpisodeId}
          aria-label="Episode details"
          title="Episode details"
        >
          <FileText size={16} />
        </button>
        <button className="secondary" onClick={exportEpisode} disabled={!selectedEpisodeId || Boolean(busy)}>
          <Download size={16} />
          Export
        </button>
      </div>
    </header>
  );

  // ─── PHASE 2: ANALYZING ──────────────────────────────────────────────────
  if (isAnalyzing) {
    const overallProgress = analysisEventProgress(visibleAnalysisEvent!);
    return (
      <>
        {topbar}
        <div className="phase-analyzing">
          {/* Left card: overall progress */}
          <div className="panel analyzing-left">
            <div className="analyzing-header">
              <div className="analyzing-icon">
                <Zap size={22} />
              </div>
              <div>
                <h2>Analyzing Episode</h2>
                <p>Generating clip candidates across platforms</p>
              </div>
            </div>

            <div className="analyzing-overall">
              <div className="analyzing-overall-head">
                <span>Overall progress</span>
                <strong>{overallProgress}%</strong>
              </div>
              <div className="analysis-progress-track large" aria-label={`Analysis progress ${overallProgress}%`}>
                <span style={{ width: `${overallProgress}%` }} />
              </div>
              <p className="analyzing-sub">{visibleAnalysisEvent!.message}</p>
            </div>

            <div className="analyzing-checklist">
              {outputSections.map((s) => {
                const enabled = analysis.sections[s.key].enabled;
                if (!enabled) return null;
                const secEvent = sectionEvents[s.key];
                const isDone = secEvent?.event_type === "analysis.section_done";
                const isRunning = secEvent && !isDone;
                return (
                  <div key={s.key} className={`analyzing-check-row ${isRunning ? "active" : isDone ? "done" : ""}`}>
                    <span
                      className="analyzing-platform-dot"
                      style={{ background: platformColors[s.key] ?? "var(--accent)" }}
                    />
                    <span className="analyzing-platform-name">{s.label}</span>
                    <span className="analyzing-platform-status">
                      {isDone ? <CheckCircle2 size={13} /> : isRunning ? <Loader2 size={13} className="spin" /> : <ChevronRight size={13} />}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right card: per-platform progress rows — each tracks its own event independently */}
          <div className="panel analyzing-right">
            <div className="panel-title">
              <Filter size={18} />
              <h2>Platform Progress</h2>
            </div>
            <div className="analyzing-platform-list">
              {outputSections.map((s) => {
                const enabled = analysis.sections[s.key].enabled;
                if (!enabled) return null;
                const secEvent = sectionEvents[s.key];
                const isDone = secEvent?.event_type === "analysis.section_done";
                const isRunning = secEvent && !isDone;
                const pct = isDone ? 100 : secEvent ? analysisEventProgress(secEvent) : 0;
                return (
                  <div key={s.key} className={`analyzing-platform-row ${isRunning ? "active" : isDone ? "done" : ""}`}>
                    <div className="analyzing-platform-row-head">
                      <span
                        className="analyzing-platform-badge"
                        style={{ background: platformGradients[s.key] ?? "var(--accent)" }}
                      >
                        {s.label[0]}
                      </span>
                      <span className="analyzing-platform-label">{s.label}</span>
                      <span className="analyzing-platform-pct">
                        {isDone ? "✓" : secEvent ? `${pct}%` : "—"}
                      </span>
                    </div>
                    <div className="analysis-progress-track">
                      <span style={{ width: `${pct}%`, background: platformGradients[s.key] ?? undefined }} />
                    </div>
                    {isRunning && secEvent.message && (
                      <span className="analyzing-platform-msg">{secEvent.message}</span>
                    )}
                    {isDone && secEvent.data?.clip_count != null && (
                      <span className="analyzing-platform-msg analyzing-platform-msg--done">
                        {secEvent.data.clip_count as number} clips generated
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </>
    );
  }

  // ─── PHASE 3: REVIEW ─────────────────────────────────────────────────────
  if (showOutputReview) {
    return (
      <>
        {topbar}
        <div className="phase-review">

          {/* ── TOP STRIP: section config + re-run ── */}
          <div className="review-strip panel">
            <div className="review-strip-sections">
              {outputSections.map((section) => {
                const sec = analysis.sections[section.key];
                const color = platformColors[section.key] ?? "var(--accent)";
                const gradient = platformGradients[section.key] ?? "var(--accent)";
                const minSec = sec.duration_min_seconds ?? section.defaultMinSeconds;
                const cardWarn = whisperxDuration !== null && sec.enabled && whisperxDuration < minSec;
                return (
                  <div
                    key={section.key}
                    className={`rs-card ${sec.enabled ? "enabled" : "disabled"}${cardWarn ? " card-too-long" : ""}`}
                    style={{ "--platform-color": color, "--platform-gradient": gradient } as React.CSSProperties}
                  >
                    <div className="rs-card-bar" style={{ background: gradient }} />
                    <div className="rs-card-inner">
                      <div className="rs-card-head">
                        <span className="rs-card-dot" />
                        <span className="rs-card-name">{section.label}</span>
                        {cardWarn && (
                          <span className="card-duration-warn" title={`Audio only ${Math.round(whisperxDuration!)}s`}>
                            <AlertTriangle size={10} />
                          </span>
                        )}
                        <label className="platform-toggle rs-toggle" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            aria-label={`${section.label} enabled`}
                            checked={sec.enabled}
                            onChange={(e) => updateSectionEnabled(section.key, e.target.checked)}
                          />
                          <span className="platform-toggle-track">
                            <span className="platform-toggle-thumb" />
                          </span>
                        </label>
                      </div>
                      <div className="rs-card-fields">
                        <span className="rs-field">
                          <small>Min</small>
                          <input
                            type="number" min={1} max={1800}
                            aria-label={`${section.label} min seconds`}
                            value={sec.duration_min_seconds ?? ""}
                            disabled={!sec.enabled}
                            onChange={(e) => updateSectionDuration(section.key, "duration_min_seconds", e.target.value === "" ? null : Number(e.target.value))}
                          />
                          <small>s</small>
                        </span>
                        <span className="rs-field">
                          <small>Max</small>
                          <input
                            type="number" min={1} max={1800}
                            aria-label={`${section.label} max seconds`}
                            value={sec.duration_max_seconds ?? ""}
                            disabled={!sec.enabled}
                            onChange={(e) => updateSectionDuration(section.key, "duration_max_seconds", e.target.value === "" ? null : Number(e.target.value))}
                          />
                          <small>s</small>
                        </span>
                        <span className="rs-field rs-field-clips">
                          <small>Clips</small>
                          <div className="platform-stepper">
                            <button type="button" className="stepper-btn"
                              disabled={!sec.enabled || sec.target_count <= 1}
                              onClick={() => updateSectionCount(section.key, sec.target_count - 1)}>−</button>
                            <span>{sec.target_count}</span>
                            <button type="button" className="stepper-btn"
                              disabled={!sec.enabled || sec.target_count >= 10}
                              onClick={() => updateSectionCount(section.key, sec.target_count + 1)}>+</button>
                          </div>
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="review-strip-actions">
              <button className="rerun-button" onClick={analyzeEpisode} disabled={!canAnalyze || Boolean(busy)}>
                <WandSparkles size={13} />
                Re-run Analysis
              </button>
              {visibleAnalysisEvent && (
                <div className={`analysis-progress ${visibleAnalysisEvent.level}`} aria-live="polite">
                  <div className="analysis-progress-head">
                    <strong>{analysisEventProgress(visibleAnalysisEvent)}%</strong>
                    <span>{visibleAnalysisEvent.message}</span>
                  </div>
                  <div className="analysis-progress-track">
                    <span style={{ width: `${analysisEventProgress(visibleAnalysisEvent)}%` }} />
                  </div>
                </div>
              )}
              {shortWhisperxSections.length > 0 && (
                <div className="section-skip-warnings">
                  {shortWhisperxSections.map((w) => {
                    const duration = Math.round(whisperxDuration!);
                    const msg = w.kind === "below_min"
                      ? `WhisperX is only ${duration}s — shorter than ${w.minSeconds}s min.`
                      : `WhisperX is only ${duration}s — clips capped at ${duration}s.`;
                    return (
                      <div key={w.key} className={`section-skip-banner ${w.kind === "below_min" ? "error" : "warn"}`}>
                        <AlertTriangle size={13} />
                        <span><strong>{w.label}</strong> — {msg}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* ── BOTTOM ROW: 30 clip list | 70 detail ── */}
          <div className="review-main">

            {/* Clip list — 30% */}
            <section className="review-board panel">
              <div className="board-head">
                <div className="panel-title">
                  <Filter size={16} />
                  <h2>Outputs</h2>
                  <span>{clips.length}</span>
                </div>
                <div className="filters">
                  <ThemedDropdown
                    label="Section"
                    value={sectionFilter}
                    options={[
                      { value: "", label: "All sections" },
                      ...outputSections.map((s) => ({ value: s.targetPlatform, label: s.label }))
                    ]}
                    onChange={setSectionFilter}
                  />
                  <ThemedDropdown
                    label="Status"
                    value={statusFilter}
                    options={statusFilterOptions}
                    onChange={setStatusFilter}
                  />
                </div>
              </div>
              <div className="clip-list">
                {groupedOutputs.map((section) => (
                  <div key={section.key} className="section-output-group">
                    <div
                      className="section-output-title"
                      style={{ borderLeftColor: platformColors[section.key] ?? "var(--accent-2)" }}
                    >
                      {section.label}
                    </div>
                    {section.items.map((clip, index) => (
                      <button
                        key={clip.id}
                        className={`clip-row ${selectedClip?.id === clip.id ? "active" : ""}`}
                        onClick={() => setSelectedClipId(clip.id)}
                      >
                        <span className="output-number">{index + 1}</span>
                        <span className="clip-row-body">
                          <strong>{clip.metadata[0]?.title || clipLabel(clip)}</strong>
                          <span className="clip-row-meta">
                            {clip.segments && clip.segments.length > 1
                              ? <>
                                  {clip.segments.map((s, i) => (
                                    <small key={i} className="clip-time-chip">{formatTime(s.start)}–{formatTime(s.end)}</small>
                                  ))}
                                  <small className="clip-time-duration">· {Math.round(clip.duration_seconds)}s</small>
                                </>
                              : <small>{formatTime(clip.start_seconds)}–{formatTime(clip.end_seconds)} · {Math.round(clip.duration_seconds)}s</small>
                            }
                            <StatusPill status={clip.status} />
                          </span>
                        </span>
                      </button>
                    ))}
                  </div>
                ))}
                {!clips.length && <div className="empty">No outputs yet</div>}
              </div>
            </section>

            {/* Clip detail — 70% */}
            <section className="review-detail panel">
            {selectedClip ? (
              <>
                {/* Sticky header */}
                <div className="detail-sticky-head">
                  <div
                    className="detail-platform-banner"
                    style={{ background: platformGradients[selectedClip.target_platform] ?? "var(--accent)" }}
                  >
                    <span className="detail-platform-name">{sectionLabel(selectedClip.target_platform)}</span>
                  </div>
                  <div className="detail-head">
                    <div>
                      <span className="eyebrow">
                        <Clock3 size={13} />
                        {selectedClip.status}
                      </span>
                      <h2>{clipLabel(selectedClip)}</h2>
                      <p>
                        {selectedClip.segments && selectedClip.segments.length > 1
                          ? `${selectedClip.segments.length} parts: ${selectedClip.segments.map(s => `${formatTime(s.start)}–${formatTime(s.end)}`).join("  +  ")}`
                          : `${formatTime(selectedClip.start_seconds)}–${formatTime(selectedClip.end_seconds)}`
                        }
                      </p>
                    </div>
                    <div className="detail-actions-sticky">
                      <button
                        className="action-approve"
                        onClick={() => setClipStatus(selectedClip, "approved")}
                        disabled={Boolean(busy)}
                        title="Approve"
                      >
                        <CheckCircle2 size={15} />
                        Approve
                      </button>
                      <button
                        className="action-reject danger"
                        onClick={() => setClipStatus(selectedClip, "rejected")}
                        disabled={Boolean(busy)}
                        title="Reject"
                      >
                        <XCircle size={15} />
                        Reject
                      </button>
                    </div>
                  </div>
                </div>

                {/* Scrollable body */}
                <div className="detail-body">
                  <div className="metadata-tabs">
                    {selectedClip.metadata.map((item, i) => (
                      <article key={`${selectedClip.id}-meta-${i}`} className="metadata-card">
                        <strong>{sectionLabel(selectedClip.target_platform)}</strong>
                        <h3>{item.title}</h3>
                        <p>{item.caption.replace(/(#\w+\s*)+$/, "").trim()}</p>
                        {item.hashtags.length > 0 && (
                          <small className="metadata-hashtags">{item.hashtags.join(" ")}</small>
                        )}
                      </article>
                    ))}
                  </div>

                  <div className="detail-section">
                    <span className="detail-section-label reasoning-label">Clip Text</span>
                    <p className="excerpt">{selectedClip.excerpt}</p>
                  </div>
                  <div className="detail-section">
                    <span className="detail-section-label reasoning-label">Why this clip</span>
                    <p className="reasoning">{selectedClip.reasoning}</p>
                  </div>

                  {selectedClip.target_platform === "youtube_shorts" && <div className="keyword-panel">
                    <div className="keyword-panel-head">
                      <div className="section-kicker">
                        <Tags size={15} />
                        YouTube keywords
                      </div>
                      <button className="secondary" onClick={() => suggestKeywords(selectedClip)} disabled={Boolean(busy)}>
                        {busy === "Keywords" ? (
                          <><Loader2 size={16} className="spin" />Suggesting</>
                        ) : (
                          <><Tags size={16} />Suggest</>
                        )}
                      </button>
                    </div>
                    {keywordError && <p className="render-error" role="alert">{keywordError}</p>}
                    {keywordSuggestions && (
                      <div className="keyword-results">
                        <div className="keyword-source-row">
                          <span className={`keyword-source ${keywordSuggestions.source}`}>{keywordSuggestions.source}</span>
                          <small>{keywordSuggestions.query}</small>
                        </div>
                        {keywordSuggestions.warning && (
                          <div className="status-line warning">{keywordSuggestions.warning}</div>
                        )}
                        <div className="keyword-groups">
                          <div>
                            <strong>SEO keywords</strong>
                            <div className="keyword-chip-grid">
                              {keywordSuggestions.seo_keywords.map((item) => (
                                <span key={item.term} className="keyword-chip" title={item.reason}>
                                  {item.term}<small>{Math.round(item.score * 100)}%</small>
                                </span>
                              ))}
                            </div>
                          </div>
                          <div>
                            <strong>YouTube tags</strong>
                            <div className="keyword-chip-grid compact">
                              {keywordSuggestions.youtube_tags.map((tag) => (
                                <span key={tag} className="keyword-chip secondary-chip">{tag}</span>
                              ))}
                            </div>
                          </div>
                          <div>
                            <strong>Hashtags</strong>
                            <div className="keyword-chip-grid compact">
                              {keywordSuggestions.hashtags.map((tag) => (
                                <span key={tag} className="keyword-chip hashtag-chip">{tag}</span>
                              ))}
                            </div>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>}

                  <div className="render-options">
                    <div className="section-kicker">
                      <Activity size={15} />
                      Render outputs
                    </div>
                    {!hasMediaAsset && (
                      <p className="render-hint">Upload a video or audio asset before rendering.</p>
                    )}
                    <div className="toggle-grid">
                      {renderOptions.map(([key, label]) => (
                        <label key={key}>
                          <input
                            type="checkbox"
                            checked={renderTypes.includes(key)}
                            onChange={(e) => updateRenderType(key, e.target.checked)}
                          />
                          {label}
                        </label>
                      ))}
                    </div>
                  </div>

                  <div className="actions">
                    <button className="danger" onClick={() => deleteOutput(selectedClip)} disabled={Boolean(busy)}>
                      <Trash2 size={16} />
                      Delete
                    </button>
                    <button
                      className="secondary"
                      onClick={() => renderClip(selectedClip)}
                      disabled={Boolean(busy) || !hasMediaAsset || renderTypes.length === 0}
                    >
                      {busy === "Render" ? (
                        <><Loader2 size={16} className="spin" />Rendering…</>
                      ) : (
                        <><Play size={16} />Render</>
                      )}
                    </button>
                  </div>

                  {renderError && <p className="render-error" role="alert">{renderError}</p>}

                  <div className="render-list">
                    {selectedClip.rendered_clips.filter(showRenderedClip).map((rendered) =>
                      rendered.status === "completed" ? (
                        <div key={rendered.id} className="render-item completed">
                          <div className="render-item-label">
                            <span>{renderTypeLabel(rendered.render_type)}</span>
                            <a
                              href={api.downloadRenderUrl(rendered.id)}
                              download={rendered.filename ?? true}
                              className="render-download-link"
                              title="Download"
                            >
                              <Download size={14} />
                            </a>
                          </div>
                          {rendered.render_type === "video" ? (
                            <video className="render-preview" controls preload="metadata" src={api.streamRenderUrl(rendered.id)} />
                          ) : (
                            <audio className="render-preview" controls preload="metadata" src={api.streamRenderUrl(rendered.id)} />
                          )}
                        </div>
                      ) : (
                        <div key={rendered.id} className={`render-item ${rendered.status}`}>
                          <span>{renderTypeLabel(rendered.render_type)} · {rendered.status}</span>
                          {rendered.error && <small>{rendered.error}</small>}
                        </div>
                      )
                    )}
                  </div>
                </div>
              </>
            ) : (
              <div className="detail-empty">
                <Filter size={32} />
                <strong>Select a clip</strong>
                <span>Click any output from the list to review it here</span>
              </div>
            )}
          </section>

          </div>{/* end review-main */}
        </div>{/* end phase-review */}
      </>
    );
  }

  // ─── PHASE 1: SETUP ──────────────────────────────────────────────────────
  return (
    <>
      {topbar}
      <div className="phase-setup">

        {/* LEFT: Intake */}
        <div className="setup-left panel">
          <div className="setup-section-head">
            <Upload size={16} />
            <h2>Episode Setup</h2>
          </div>

          <form id="context-form" className="stack" onSubmit={saveContext}>
            <p className="setup-hint">The PRISM Agent uses this to personalise clip selection, captions, and hashtags for your audience.</p>
            <div className="two-col">
              <label>
                Host name
                <input
                  value={contextForm.host_name}
                  onChange={(e) => setContextForm({ ...contextForm, host_name: e.target.value })}
                  placeholder="e.g. John Smith"
                />
              </label>
              <label>
                Guest name
                <input
                  value={contextForm.guest_name}
                  onChange={(e) => setContextForm({ ...contextForm, guest_name: e.target.value })}
                  placeholder="e.g. Jane Doe"
                />
              </label>
            </div>
            <label>
              Guest title &amp; company
              <input
                value={contextForm.guest_role}
                onChange={(e) => setContextForm({ ...contextForm, guest_role: e.target.value })}
                placeholder="e.g. CEO @ Mosaic ML"
              />
            </label>
            <label>
              Main topic / hook
              <input
                value={contextForm.hot_topic}
                onChange={(e) => setContextForm({ ...contextForm, hot_topic: e.target.value })}
                placeholder="e.g. Why deterministic AI beats probabilistic models for enterprise"
              />
            </label>
            <label>
              Target audience (ICP)
              <textarea
                value={contextForm.icp}
                onChange={(e) => setContextForm({ ...contextForm, icp: e.target.value })}
                placeholder="e.g. B2B SaaS CTOs and VPs of Engineering evaluating AI infrastructure"
                rows={2}
              />
            </label>
            <label>
              Editorial notes <span className="setup-label-hint">(what to find or avoid)</span>
              <textarea
                value={contextForm.episode_plan}
                onChange={(e) => setContextForm({ ...contextForm, episode_plan: e.target.value })}
                placeholder="e.g. Focus on the ROI story in minutes 12–28. Avoid the intro banter."
                rows={2}
              />
            </label>
          </form>

          {/* Assets */}
          <div className="setup-block">
            <div className="setup-block-head">
              <Layers3 size={15} />
              <span>Media <span className="setup-label-hint">— enables rendering &amp; auto-transcription</span></span>
            </div>
            {(() => {
              const audioAsset = existingAssets.find((a) => a.asset_type === "audio");
              const videoAsset = existingAssets.find((a) => a.asset_type === "video");
              const hasTranscript = (selectedEpisode.whisperx_segment_count ?? 0) > 0;
              // Audio extracted from video has filename ending in _extracted.m4a
              const audioIsExtracted = audioAsset?.filename.endsWith("_extracted.m4a") ?? false;
              // Video was source if the only audio asset is the extracted one
              const videoWasSource = hasTranscript && videoAsset && audioIsExtracted;
              // User uploaded audio directly
              const audioWasSource = hasTranscript && audioAsset && !audioIsExtracted;
              const transcriptionDone = hasTranscript;
              return (
            <div className="setup-asset-grid">
              {/* Audio */}
              <div className={`setup-asset-card${videoWasSource ? " asset-card-locked" : ""}`}>
                <div className="setup-asset-icon"><Mic2 size={20} /></div>
                <strong>Audio</strong>
                {videoWasSource ? (
                  <div className="asset-source-badge">
                    <CheckCircle2 size={12} /> Extracted &amp; transcribed from video
                  </div>
                ) : audioAsset ? (
                  <div className="existing-asset-row">
                    <span className="existing-asset-name" title={audioAsset.filename}>{audioAsset.filename}</span>
                    <button type="button" className="existing-asset-delete" onClick={() => deleteAsset(audioAsset.id)} title="Remove">
                      <Trash2 size={12} />
                    </button>
                  </div>
                ) : (
                  <label className="upload-file-label">
                    <input
                      key={`${selectedEpisodeId}-audio-${audioUploadState}`}
                      type="file"
                      accept="audio/*"
                      disabled={!selectedEpisodeId || audioUploadState === "uploading"}
                      onChange={(e) => {
                        const f = e.currentTarget.files?.[0];
                        if (f) { setAudioAssetFile(f); autoUploadAsset(f, "audio"); }
                      }}
                    />
                    {audioUploadState === "uploading"
                      ? <UploadStatus state="uploading" />
                      : <span className="upload-file-cta"><Upload size={12} /> Choose file</span>}
                  </label>
                )}
                {transcriptionEvent?.episode_id === selectedEpisodeId && transcriptionAssetType === "audio" && (
                  <div className={`upload-hint transcription-status transcription-status--${transcriptionEvent.level}`}>
                    {typeof transcriptionEvent.progress === "number" && (
                      <>
                        <div className="transcription-progress-header">
                          <span className="transcription-step-label">
                            {transcriptionEvent.data?.step != null ? String(transcriptionEvent.data.step) : transcriptionEvent.message}
                          </span>
                          <span className="transcription-percent">{transcriptionEvent.progress}%</span>
                        </div>
                        <div className="transcription-progress-bar">
                          <div className="transcription-progress-fill" style={{ width: `${transcriptionEvent.progress}%` }} />
                        </div>
                      </>
                    )}
                    {transcriptionEvent.event_type !== "transcription.step" && (
                      <span className="transcription-status-message">{transcriptionEvent.message}</span>
                    )}
                  </div>
                )}
                {audioWasSource && (
                  <div className="asset-source-badge asset-source-badge--success">
                    <CheckCircle2 size={12} /> Transcribed
                  </div>
                )}
              </div>

              {/* Video */}
              <div className={`setup-asset-card${audioWasSource ? " asset-card-secondary" : ""}`}>
                <div className="setup-asset-icon"><FileVideo size={20} /></div>
                <strong>Video {audioWasSource && <span className="asset-type-note">— audio used for transcription</span>}</strong>
                {videoAsset && (
                  <div className="existing-asset-row">
                    <span className="existing-asset-name" title={videoAsset.filename}>{videoAsset.filename}</span>
                    <button type="button" className="existing-asset-delete" onClick={() => deleteAsset(videoAsset.id)} title="Remove">
                      <Trash2 size={12} />
                    </button>
                  </div>
                )}
                {!videoAsset && (
                  <label className="upload-file-label">
                    <input
                      key={`${selectedEpisodeId}-video-${videoUploadState}`}
                      type="file"
                      accept="video/*"
                      disabled={!selectedEpisodeId || videoUploadState === "uploading"}
                      onChange={(e) => {
                        const f = e.currentTarget.files?.[0];
                        if (f) { setVideoAssetFile(f); autoUploadAsset(f, "video"); }
                      }}
                    />
                    {videoUploadState === "uploading"
                      ? <UploadStatus state="uploading" />
                      : <span className="upload-file-cta"><Upload size={12} /> Choose file</span>}
                  </label>
                )}
                {transcriptionEvent?.episode_id === selectedEpisodeId && transcriptionAssetType === "video" && (
                  <div className={`upload-hint transcription-status transcription-status--${transcriptionEvent.level}`}>
                    {typeof transcriptionEvent.progress === "number" && (
                      <>
                        <div className="transcription-progress-header">
                          <span className="transcription-step-label">
                            {transcriptionEvent.data?.step != null ? String(transcriptionEvent.data.step) : transcriptionEvent.message}
                          </span>
                          <span className="transcription-percent">{transcriptionEvent.progress}%</span>
                        </div>
                        <div className="transcription-progress-bar">
                          <div className="transcription-progress-fill" style={{ width: `${transcriptionEvent.progress}%` }} />
                        </div>
                      </>
                    )}
                    {transcriptionEvent.event_type !== "transcription.step" && (
                      <span className="transcription-status-message">{transcriptionEvent.message}</span>
                    )}
                  </div>
                )}
              </div>
            </div>
          );
        })()}
          </div>

          {/* Documents */}
          <div className="setup-block">
            <div className="setup-block-head">
              <FileText size={15} />
              <span>Supporting docs <span className="setup-label-hint">— brand guides, show notes, questions</span></span>
            </div>
            {/* Show already-uploaded docs with delete */}
            {existingAssets.filter((a) => a.asset_type === "guest_document").map((doc) => (
              <div key={doc.id} className="existing-asset-row" style={{ marginBottom: 4 }}>
                <FileText size={12} style={{ flexShrink: 0, color: "var(--muted)" }} />
                <span className="existing-asset-name" title={doc.filename}>{doc.filename}</span>
                <button type="button" className="existing-asset-delete" onClick={() => deleteAsset(doc.id)} title="Remove">
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
            <label className="upload-file-label upload-file-label--wide">
              <input
                key={`${selectedEpisodeId}-documents-${documentInputKey}`}
                type="file"
                multiple
                accept={DOCUMENT_ACCEPT}
                disabled={!selectedEpisodeId || docsUploadState === "uploading"}
                onChange={(e) => {
                  const files = Array.from(e.currentTarget.files ?? []);
                  if (files.length) { setDocumentFiles(files); autoUploadDocuments(files); }
                }}
              />
              {docsUploadState === "uploading"
                ? <UploadStatus state="uploading" />
                : <span className="upload-file-cta"><Upload size={12} /> Add more files</span>}
            </label>
            {docsUploadState === "error" && <UploadStatus state="error" />}
          </div>

          {/* Transcript */}
          {(() => {
            const hasExistingTranscript = (selectedEpisode.transcript_segment_count ?? 0) > 0;
            const hasWhisperx = (selectedEpisode.whisperx_segment_count ?? 0) > 0;
            const transcriptReady = hasExistingTranscript || hasWhisperx;
            const transcriptAsset = existingAssets.find((a) => a.asset_type === "transcript_source");
            const showIdle = !transcriptReady || transcriptFile != null || transcriptText !== "" || transcriptUploadState !== "idle";
            return (
            <div className="setup-block">
              <div className="setup-block-head">
                <FileText size={15} />
                <span>Transcript <span className="setup-label-hint">— file or paste</span></span>
              </div>

              {/* Existing transcript from previous session */}
              {transcriptReady && !transcriptFile && !transcriptText && transcriptUploadState === "idle" && (() => {
                return (
                  <div className="transcript-existing-row">
                    {hasWhisperx ? (
                      /* WhisperX active — show status, optionally show named transcript too */
                      <div className="transcript-whisperx-block">
                        <div className="asset-source-badge asset-source-badge--success">
                          <CheckCircle2 size={12} />
                          {`WhisperX — ${selectedEpisode.whisperx_segment_count} segments`}
                          <span className="transcript-whisperx-note">· re-upload audio to redo</span>
                        </div>
                        {transcriptAsset && (
                          <div className="existing-asset-row">
                            <FileText size={12} style={{ flexShrink: 0, color: "var(--muted)" }} />
                            <span className="existing-asset-name" title={transcriptAsset.filename}>
                              {transcriptAsset.filename}
                            </span>
                            <span className="existing-asset-segments">speaker names</span>
                            <button type="button" className="existing-asset-delete"
                              onClick={() => deleteAsset(transcriptAsset.id)} title="Remove">
                              <Trash2 size={12} />
                            </button>
                          </div>
                        )}
                        {!transcriptAsset && (
                          <label className="upload-file-label upload-file-label--wide">
                            <input
                              key={`${selectedEpisodeId}-transcript`}
                              type="file"
                              accept={TRANSCRIPT_ACCEPT}
                              disabled={!selectedEpisodeId}
                              onChange={(e) => {
                                const f = e.currentTarget.files?.[0] ?? null;
                                if (f) { setTranscriptFile(f); autoUploadTranscript(f, ""); }
                              }}
                            />
                            <span className="upload-file-cta upload-file-cta--speaker">
                              <Upload size={12} />
                              Add named transcript for speaker mapping (optional)
                            </span>
                          </label>
                        )}
                      </div>
                    ) : transcriptAsset ? (
                      /* Manual file — show filename + delete + replace */
                      <>
                        <div className="existing-asset-row" style={{ flex: 1 }}>
                          <FileText size={12} style={{ flexShrink: 0, color: "var(--muted)" }} />
                          <span className="existing-asset-name" title={transcriptAsset.filename}>
                            {transcriptAsset.filename}
                          </span>
                          <span className="existing-asset-segments">
                            {selectedEpisode.transcript_segment_count} segs
                          </span>
                          <button type="button" className="existing-asset-delete"
                            onClick={() => deleteAsset(transcriptAsset.id)} title="Remove">
                            <Trash2 size={12} />
                          </button>
                        </div>
                        <button type="button" className="transcript-replace-link"
                          onClick={() => setTranscriptUploadState("idle")}>
                          Replace
                        </button>
                      </>
                    ) : (
                      /* Pasted text — segments exist but no file, allow replace */
                      <>
                        <div className="asset-source-badge asset-source-badge--success" style={{ flex: 1 }}>
                          <CheckCircle2 size={12} />
                          {`Transcript — ${selectedEpisode.transcript_segment_count} segments (pasted)`}
                        </div>
                        <button type="button" className="transcript-replace-link"
                          onClick={() => setTranscriptUploadState("idle")}>
                          Replace
                        </button>
                      </>
                    )}
                  </div>
                );
              })()}

              {/* Upload / paste UI — shown when no transcript yet, or user wants to replace */}
              {showIdle && (
                transcriptFile ? (
                  <div className="transcript-file-mode">
                    {transcriptUploadState === "uploading" && <UploadStatus state="uploading" />}
                    {transcriptUploadState === "done" && (
                      <UploadStatus state="done" onReplace={() => { setTranscriptFile(null); setTranscriptUploadState("idle"); }} />
                    )}
                    {transcriptUploadState === "error" && <UploadStatus state="error" />}
                    {transcriptUploadState === "idle" && (
                      <div className="existing-asset-row">
                        <FileText size={12} style={{ flexShrink: 0, color: "var(--muted)" }} />
                        <span className="existing-asset-name">{transcriptFile.name}</span>
                        <button type="button" className="existing-asset-delete"
                          onClick={() => setTranscriptFile(null)} title="Remove">
                          <Trash2 size={12} />
                        </button>
                      </div>
                    )}
                  </div>
                ) : transcriptText ? (
                  <div className="transcript-paste-mode">
                    <textarea
                      className="transcript-box"
                      value={transcriptText}
                      onChange={(e) => setTranscriptText(e.target.value)}
                      placeholder="Paste timestamped transcript here…"
                      onBlur={(e) => { if (e.target.value.trim()) autoUploadTranscript(null, e.target.value); }}
                    />
                    {transcriptUploadState === "uploading" && <UploadStatus state="uploading" />}
                    {transcriptUploadState === "done" && (
                      <UploadStatus state="done" onReplace={() => { setTranscriptText(""); setTranscriptUploadState("idle"); }} />
                    )}
                    {transcriptUploadState === "error" && <UploadStatus state="error" />}
                  </div>
                ) : (
                  <div className="transcript-idle">
                    <textarea
                      className="transcript-box"
                      value={transcriptText}
                      onChange={(e) => setTranscriptText(e.target.value)}
                      placeholder="Paste timestamped transcript here…"
                    />
                    <div className="transcript-or"><span>or</span></div>
                    <label className="upload-file-label upload-file-label--wide">
                      <input
                        key={`${selectedEpisodeId}-transcript`}
                        type="file"
                        accept={TRANSCRIPT_ACCEPT}
                        disabled={!selectedEpisodeId}
                        onChange={(e) => {
                          const f = e.currentTarget.files?.[0] ?? null;
                          if (f) { setTranscriptFile(f); autoUploadTranscript(f, ""); }
                        }}
                      />
                      <span className="upload-file-cta"><Upload size={12} /> Upload .vtt / .srt / .txt file</span>
                    </label>
                  </div>
                )
              )}
            </div>
            );
          })()}

          {/* Save context — at the very bottom after all uploads */}
          <button
            type="submit"
            form="context-form"
            className="setup-save-btn"
            disabled={!selectedEpisodeId || Boolean(busy)}
          >
            <CheckCircle2 size={15} />
            Save context
          </button>
        </div>

        {/* RIGHT: Output Sections + Run Analysis */}
        <div className="setup-right panel">
          <div className="setup-section-head">
            <Scissors size={16} />
            <h2>Output Sections</h2>
          </div>

          <div className="platform-card-grid">
            {outputSections.map((section) => {
              const sec = analysis.sections[section.key];
              const color = platformColors[section.key] ?? "var(--accent)";
              const gradient = platformGradients[section.key] ?? "var(--accent)";
              const minSec = sec.duration_min_seconds ?? section.defaultMinSeconds;
              const cardWarn = whisperxDuration !== null && sec.enabled && whisperxDuration < minSec;
              return (
                <div
                  key={section.key}
                  className={`platform-card ${sec.enabled ? "enabled" : "disabled"}${cardWarn ? " card-too-long" : ""}`}
                  style={{ "--platform-color": color, "--platform-gradient": gradient } as React.CSSProperties}
                >
                  <div className="platform-card-bar" style={{ background: gradient }} />
                  <div className="platform-card-top">
                    <div className="platform-card-top-row">
                      <span className="platform-card-dot" />
                      {cardWarn && (
                        <span className="card-duration-warn" title={`Audio is only ${Math.round(whisperxDuration!)}s — shorter than ${minSec}s minimum`}>
                          <AlertTriangle size={11} /> too short
                        </span>
                      )}
                      <label className="platform-toggle" style={{ marginLeft: "auto" }}>
                        <input
                          type="checkbox"
                          aria-label={`${section.label} enabled`}
                          checked={sec.enabled}
                          onChange={(e) => updateSectionEnabled(section.key, e.target.checked)}
                        />
                        <span className="platform-toggle-track">
                          <span className="platform-toggle-thumb" />
                        </span>
                      </label>
                    </div>
                    <span className="platform-card-name">{section.label}</span>
                  </div>

                  <div className="platform-card-body">
                    <div className="platform-card-row">
                      <span className="platform-card-label">Min</span>
                      <input
                        aria-label={`${section.label} min seconds`}
                        type="number"
                        min={1}
                        max={1800}
                        value={sec.duration_min_seconds ?? ""}
                        disabled={!sec.enabled}
                        onChange={(e) =>
                          updateSectionDuration(section.key, "duration_min_seconds", e.target.value === "" ? null : Number(e.target.value))
                        }
                      />
                      <span className="platform-card-unit">s</span>
                    </div>
                    <div className="platform-card-row">
                      <span className="platform-card-label">Max</span>
                      <input
                        aria-label={`${section.label} max seconds`}
                        type="number"
                        min={1}
                        max={1800}
                        value={sec.duration_max_seconds ?? ""}
                        disabled={!sec.enabled}
                        onChange={(e) =>
                          updateSectionDuration(section.key, "duration_max_seconds", e.target.value === "" ? null : Number(e.target.value))
                        }
                      />
                      <span className="platform-card-unit">s</span>
                    </div>
                    <div className="platform-card-row">
                      <span className="platform-card-label">Clips</span>
                      <div className="platform-stepper">
                        <button
                          type="button"
                          className="stepper-btn"
                          disabled={!sec.enabled || sec.target_count <= 1}
                          onClick={() => updateSectionCount(section.key, sec.target_count - 1)}
                        >−</button>
                        <span>{sec.target_count}</span>
                        <button
                          type="button"
                          className="stepper-btn"
                          disabled={!sec.enabled || sec.target_count >= 10}
                          onClick={() => updateSectionCount(section.key, sec.target_count + 1)}
                        >+</button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Run Analysis right below cards */}
          <div className="setup-run-footer">
            {(!canAnalyze || isTranscribing) && (
              <div className="setup-run-hints">
                {!selectedEpisodeId && <span>⚠ Select or create an episode</span>}
                {selectedEpisodeId && isTranscribing && (
                  <span>⏳ Transcription in progress — analysis will be available once WhisperX finishes</span>
                )}
                {selectedEpisodeId && !isTranscribing && !hasAnyContent && (
                  <span>⚠ Upload audio, video, or a transcript to continue</span>
                )}
                {selectedEpisodeId && !isTranscribing && hasAnyContent && !outputSections.some((s) => analysis.sections[s.key].enabled) && (
                  <span>⚠ Enable at least one section</span>
                )}
              </div>
            )}
            <button className="analysis-run-button" onClick={analyzeEpisode} disabled={!canAnalyze || Boolean(busy)}>
              <WandSparkles size={16} />
              Run Analysis
            </button>
            {shortWhisperxSections.length > 0 && (
              <div className="section-skip-warnings">
                {shortWhisperxSections.map((w) => {
                  const duration = Math.round(whisperxDuration ?? 0);
                  const msg = w.kind === "below_min"
                    ? `WhisperX transcript is only ${duration}s — shorter than the ${w.minSeconds}s minimum. No clips can be generated. Re-run transcription on the full audio.`
                    : `WhisperX transcript is only ${duration}s — shorter than the ${w.maxSeconds}s maximum. Clips will be capped at ${duration}s instead of up to ${w.maxSeconds}s.`;
                  return (
                    <div key={w.key} className={`section-skip-banner ${w.kind === "below_min" ? "error" : "warn"}`}>
                      <AlertTriangle size={15} />
                      <span>
                        <strong>{w.label}</strong>
                        {" — "}
                        {msg}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <label className="setup-direction-label">
            Optional direction
            <textarea
              value={analysis.custom_instructions ?? ""}
              onChange={(e) => setAnalysis({ ...analysis, custom_instructions: e.target.value })}
              placeholder="Focus on AI governance, avoid salesy outputs"
            />
          </label>
        </div>
      </div>
    </>
  );
}
