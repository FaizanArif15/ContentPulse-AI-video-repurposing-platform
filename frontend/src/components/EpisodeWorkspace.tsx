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
    const progress = analysisEventProgress(visibleAnalysisEvent!);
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
                <strong>{progress}%</strong>
              </div>
              <div className="analysis-progress-track large" aria-label={`Analysis progress ${progress}%`}>
                <span style={{ width: `${progress}%` }} />
              </div>
              <p className="analyzing-sub">
                {visibleAnalysisEvent!.data?.section_label != null
                  ? String(visibleAnalysisEvent!.data.section_label)
                  : visibleAnalysisEvent!.message}
              </p>
            </div>

            <div className="analyzing-checklist">
              {outputSections.map((s) => {
                const enabled = analysis.sections[s.key].enabled;
                if (!enabled) return null;
                const isActive =
                  visibleAnalysisEvent!.data?.section_label != null &&
                  String(visibleAnalysisEvent!.data.section_label).toLowerCase().includes(s.label.toLowerCase());
                return (
                  <div key={s.key} className={`analyzing-check-row ${isActive ? "active" : ""}`}>
                    <span
                      className="analyzing-platform-dot"
                      style={{ background: platformColors[s.key] ?? "var(--accent)" }}
                    />
                    <span className="analyzing-platform-name">{s.label}</span>
                    <span className="analyzing-platform-status">
                      {isActive ? <Loader2 size={13} className="spin" /> : <ChevronRight size={13} />}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right card: per-platform progress rows */}
          <div className="panel analyzing-right">
            <div className="panel-title">
              <Filter size={18} />
              <h2>Platform Progress</h2>
            </div>
            <div className="analyzing-platform-list">
              {outputSections.map((s) => {
                const enabled = analysis.sections[s.key].enabled;
                if (!enabled) return null;
                const isActive =
                  visibleAnalysisEvent!.data?.section_label != null &&
                  String(visibleAnalysisEvent!.data.section_label).toLowerCase().includes(s.label.toLowerCase());
                const pct = isActive ? progress : 0;
                return (
                  <div key={s.key} className={`analyzing-platform-row ${isActive ? "active" : ""}`}>
                    <div className="analyzing-platform-row-head">
                      <span
                        className="analyzing-platform-badge"
                        style={{ background: platformGradients[s.key] ?? "var(--accent)" }}
                      >
                        {s.label[0]}
                      </span>
                      <span className="analyzing-platform-label">{s.label}</span>
                      <span className="analyzing-platform-pct">{isActive ? `${pct}%` : "—"}</span>
                    </div>
                    <div className="analysis-progress-track">
                      <span style={{ width: `${pct}%`, background: platformGradients[s.key] ?? undefined }} />
                    </div>
                    {isActive && visibleAnalysisEvent!.message && (
                      <span className="analyzing-platform-msg">{visibleAnalysisEvent!.message}</span>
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

          {/* Left: compact config */}
          <aside className="review-config panel">
            <div className="panel-title">
              <Scissors size={18} />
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
                        <label className="platform-toggle" style={{ marginLeft: "auto" }} onClick={(e) => e.stopPropagation()}>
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
                            disabled={sec.target_count <= 1}
                            onClick={() => updateSectionCount(section.key, sec.target_count - 1)}
                          >−</button>
                          <span>{sec.target_count}</span>
                          <button
                            type="button"
                            className="stepper-btn"
                            disabled={sec.target_count >= 10}
                            onClick={() => updateSectionCount(section.key, sec.target_count + 1)}
                          >+</button>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Re-run immediately below cards */}
            <button className="rerun-button" onClick={analyzeEpisode} disabled={!canAnalyze || Boolean(busy)}>
              <WandSparkles size={14} />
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
          </aside>

          {/* Center: clip list */}
          <section className="review-board panel">
            <div className="board-head">
              <div className="panel-title">
                <Filter size={18} />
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

          {/* Right: clip detail */}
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

                  <div className="keyword-panel">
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
                  </div>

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
        </div>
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
            <h2>Episode Context</h2>
          </div>

          <form className="stack" onSubmit={saveContext}>
            <div className="two-col">
              <label>
                Guest name
                <input
                  value={contextForm.guest_name}
                  onChange={(e) => setContextForm({ ...contextForm, guest_name: e.target.value })}
                  placeholder="Guest name"
                />
              </label>
              <label>
                Company
                <input
                  value={contextForm.guest_company}
                  onChange={(e) => setContextForm({ ...contextForm, guest_company: e.target.value })}
                  placeholder="Guest company"
                />
              </label>
            </div>
            <label>
              Role
              <input
                value={contextForm.guest_role}
                onChange={(e) => setContextForm({ ...contextForm, guest_role: e.target.value })}
                placeholder="Guest role or title"
              />
            </label>
            <label>
              Ideal Customer Profile
              <textarea
                value={contextForm.icp}
                onChange={(e) => setContextForm({ ...contextForm, icp: e.target.value })}
                placeholder="Describe the ideal audience for these outputs"
              />
            </label>
            <div className="two-col">
              <label>
                Hot topic
                <input
                  value={contextForm.hot_topic}
                  onChange={(e) => setContextForm({ ...contextForm, hot_topic: e.target.value })}
                  placeholder="Main topic or angle"
                />
              </label>
              <label>
                Episode plan
                <input
                  value={contextForm.episode_plan}
                  onChange={(e) => setContextForm({ ...contextForm, episode_plan: e.target.value })}
                  placeholder="Notes on what to find or avoid"
                />
              </label>
            </div>
            <button type="submit" className="secondary" disabled={!selectedEpisodeId || Boolean(busy)}>
              <CheckCircle2 size={16} />
              Save Context
            </button>
          </form>

          {/* Assets */}
          <div className="setup-block">
            <div className="setup-block-head">
              <Layers3 size={15} />
              <span>Assets</span>
            </div>
            <div className="setup-asset-grid">
              <form className="setup-asset-card" onSubmit={(e) => uploadAsset(e, "audio")}>
                <div className="setup-asset-icon">
                  <Mic2 size={20} />
                </div>
                <strong>Audio</strong>
                <FilePicker
                  id={`${selectedEpisodeId}-audio-file`}
                  key={`${selectedEpisodeId}-audio-${audioAssetFile?.name ?? "empty"}`}
                  accept="audio/*"
                  ariaLabel="Audio file"
                  selectedText={audioAssetFile?.name ?? ""}
                  emptyText="No audio selected"
                  actionText="Browse audio file"
                  onFilesSelected={(files) => setAudioAssetFile(files?.[0] ?? null)}
                />
                <button type="submit" disabled={!audioAssetFile || !selectedEpisodeId || Boolean(busy)}>
                  <Mic2 size={15} />
                  Upload &amp; Transcribe
                </button>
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
              </form>

              <form className="setup-asset-card" onSubmit={(e) => uploadAsset(e, "video")}>
                <div className="setup-asset-icon">
                  <FileVideo size={20} />
                </div>
                <strong>Video</strong>
                <FilePicker
                  id={`${selectedEpisodeId}-video-file`}
                  key={`${selectedEpisodeId}-video-${videoAssetFile?.name ?? "empty"}`}
                  accept="video/*"
                  ariaLabel="Video file"
                  selectedText={videoAssetFile?.name ?? ""}
                  emptyText="No video selected"
                  actionText="Browse video file"
                  onFilesSelected={(files) => setVideoAssetFile(files?.[0] ?? null)}
                />
                <button type="submit" disabled={!videoAssetFile || !selectedEpisodeId || Boolean(busy)}>
                  <FileVideo size={15} />
                  Upload &amp; Transcribe
                </button>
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
              </form>
            </div>
          </div>

          {/* Documents */}
          <form className="setup-block stack" onSubmit={uploadDocuments}>
            <div className="setup-block-head">
              <FileText size={15} />
              <span>Documents</span>
            </div>
            <div className="upload-row">
              <FilePicker
                id={`${selectedEpisodeId}-documents-file`}
                key={`${selectedEpisodeId}-documents-${documentInputKey}`}
                multiple
                accept={DOCUMENT_ACCEPT}
                ariaLabel="Document files"
                selectedText={documentSelectionLabel(documentFiles)}
                emptyText="No documents selected"
                actionText="Browse PDF, DOCX, TXT, CSV, VTT, or SRT"
                onFilesSelected={(files) => setDocumentFiles(Array.from(files ?? []))}
              />
              <button type="submit" disabled={!canUploadDocuments}>
                <FileText size={16} />
                Upload
              </button>
            </div>
            {documentFiles.length > 0 && (
              <div className="selected-file-list" aria-label="Selected documents">
                {documentFiles.map((f) => (
                  <span key={`${f.name}-${f.lastModified}`}>{f.name}</span>
                ))}
              </div>
            )}
          </form>

          {/* Transcript */}
          <form className="setup-block stack" onSubmit={uploadTranscript}>
            <div className="setup-block-head">
              <FileText size={15} />
              <span>Transcript</span>
            </div>
            <label>
              <textarea
                className="transcript-box"
                value={transcriptText}
                onChange={(e) => setTranscriptText(e.target.value)}
                placeholder="Paste timestamped transcript"
              />
            </label>
            <FilePicker
              id={`${selectedEpisodeId}-transcript-file`}
              key={`${selectedEpisodeId}-transcript-${transcriptFile?.name ?? "empty"}`}
              accept={TRANSCRIPT_ACCEPT}
              ariaLabel="Transcript file"
              selectedText={transcriptFile?.name ?? ""}
              emptyText="No transcript file selected"
              actionText="Browse transcript file"
              onFilesSelected={(files) => setTranscriptFile(files?.[0] ?? null)}
            />
            {transcriptFile && <p className="upload-hint">Transcript file selected - will be parsed for timestamps.</p>}
            <button type="submit" disabled={!canUploadTranscript}>
              <Upload size={16} />
              Parse Transcript
            </button>
          </form>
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
