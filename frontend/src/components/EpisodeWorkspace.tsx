import { Dispatch, FormEvent, SetStateAction } from "react";
import {
  Activity,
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
  XCircle
} from "lucide-react";
import { api } from "../lib/api";
import {
  DOCUMENT_ACCEPT,
  TRANSCRIPT_ACCEPT,
  analysisEventProgress,
  clipLabel,
  formatDurationRange,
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

type GroupedOutputSection = OutputSection & {
  items: Clip[];
};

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
  canUploadTranscript: boolean;
  canUploadDocuments: boolean;
  hasMediaAsset: boolean;
  visibleAnalysisEvent: AnalysisEvent | null;
  transcriptionEvent: AnalysisEvent | null;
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
  canUploadTranscript,
  canUploadDocuments,
  hasMediaAsset,
  visibleAnalysisEvent,
  transcriptionEvent,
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
  return (
    <>
      <header className="topbar">
        <div className="topbar-copy">
          <span className="eyebrow">
            <Radio size={14} />
            Review Operations
          </span>
          <input
            className="topbar-title-input"
            value={episodeTitle}
            onChange={(event) => setEpisodeTitle(event.target.value)}
            aria-label="Episode title"
            placeholder="Untitled episode"
          />
          <p>{selectedEpisode.context?.guest_name ?? "Create or select an episode"}</p>
        </div>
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

      {showOutputReview && (
        <section className="metrics-strip" aria-label="Output metrics">
          <div>
            <span>{clips.length}</span>
            <small>Total outputs</small>
          </div>
          <div>
            <span>{approvedCount}</span>
            <small>Approved</small>
          </div>
          <div>
            <span>{rejectedCount}</span>
            <small>Rejected</small>
          </div>
        </section>
      )}

      <div className="grid-layout">
        {!showOutputReview && (
        <section className="panel intake" id="intake">
          <div className="panel-title">
            <Upload size={18} />
            <h2>Intake</h2>
          </div>

          <form className="stack" onSubmit={saveContext}>
            <div className="two-col">
              <label>
                Guest name
                <input
                  value={contextForm.guest_name}
                  onChange={(event) => setContextForm({ ...contextForm, guest_name: event.target.value })}
                  placeholder="Guest name"
                />
              </label>
              <label>
                Company
                <input
                  value={contextForm.guest_company}
                  onChange={(event) => setContextForm({ ...contextForm, guest_company: event.target.value })}
                  placeholder="Guest company"
                />
              </label>
            </div>
            <label>
              Role
              <input
                value={contextForm.guest_role}
                onChange={(event) => setContextForm({ ...contextForm, guest_role: event.target.value })}
                placeholder="Guest role or title"
              />
            </label>
            <label>
              Ideal Customer Profile
              <textarea
                value={contextForm.icp}
                onChange={(event) => setContextForm({ ...contextForm, icp: event.target.value })}
                placeholder="Describe the ideal audience for these outputs"
              />
            </label>
            <label>
              Hot topic
              <input
                value={contextForm.hot_topic}
                onChange={(event) => setContextForm({ ...contextForm, hot_topic: event.target.value })}
                placeholder="Main topic or angle for this episode"
              />
            </label>
            <label>
              Episode plan
              <textarea
                value={contextForm.episode_plan}
                onChange={(event) => setContextForm({ ...contextForm, episode_plan: event.target.value })}
                placeholder="Optional notes for what to find or avoid"
              />
            </label>
            <button type="submit" disabled={!selectedEpisodeId || Boolean(busy)}>
              <CheckCircle2 size={16} />
              Save Context
            </button>
          </form>

          <div className="stack upload-block">
            <div className="section-kicker">
              <Layers3 size={15} />
              Assets
            </div>
            <div className="asset-upload-grid">
              <form className="asset-upload-row" onSubmit={(event) => uploadAsset(event, "audio")}>
                <div className="asset-upload-head">
                  <Mic2 size={16} />
                  <strong>Audio</strong>
                </div>
                <input
                  key={`${selectedEpisodeId}-audio`}
                  type="file"
                  accept="audio/*"
                  onChange={(event) => setAudioAssetFile(event.currentTarget.files?.[0] ?? null)}
                />
                <button type="submit" disabled={!audioAssetFile || !selectedEpisodeId || Boolean(busy)}>
                  <Mic2 size={16} />
                  Upload &amp; Transcribe
                </button>
                {transcriptionEvent?.episode_id === selectedEpisodeId && (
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
                          <div
                            className="transcription-progress-fill"
                            style={{ width: `${transcriptionEvent.progress}%` }}
                          />
                        </div>
                      </>
                    )}
                    {transcriptionEvent.event_type !== "transcription.step" && (
                      <span className="transcription-status-message">{transcriptionEvent.message}</span>
                    )}
                  </div>
                )}
              </form>
              <form className="asset-upload-row" onSubmit={(event) => uploadAsset(event, "video")}>
                <div className="asset-upload-head">
                  <FileVideo size={16} />
                  <strong>Video</strong>
                </div>
                <input
                  key={`${selectedEpisodeId}-video`}
                  type="file"
                  accept="video/*"
                  onChange={(event) => setVideoAssetFile(event.currentTarget.files?.[0] ?? null)}
                />
                <button type="submit" disabled={!videoAssetFile || !selectedEpisodeId || Boolean(busy)}>
                  <FileVideo size={16} />
                  Upload Video
                </button>
              </form>
            </div>
          </div>

          <form className="stack upload-block" onSubmit={uploadDocuments}>
            <div className="section-kicker">
              <FileText size={15} />
              Documents
            </div>
            <div className="upload-row">
              <input
                key={`${selectedEpisodeId}-documents-${documentInputKey}`}
                type="file"
                multiple
                accept={DOCUMENT_ACCEPT}
                onChange={(event) => setDocumentFiles(Array.from(event.currentTarget.files ?? []))}
              />
              <button type="submit" disabled={!canUploadDocuments}>
                <FileText size={16} />
                Upload Documents
              </button>
            </div>
            {documentFiles.length > 0 && (
              <div className="selected-file-list" aria-label="Selected documents">
                {documentFiles.map((file) => (
                  <span key={`${file.name}-${file.lastModified}`}>{file.name}</span>
                ))}
              </div>
            )}
          </form>

          <form className="stack upload-block transcript-upload-block" onSubmit={uploadTranscript}>
            <div className="section-kicker">
              <FileText size={15} />
              Transcript
            </div>
            <label>
              <textarea
                className="transcript-box"
                value={transcriptText}
                onChange={(event) => setTranscriptText(event.target.value)}
                placeholder="Paste timestamped transcript"
              />
            </label>
            <input
              key={`${selectedEpisodeId}-transcript`}
              type="file"
              accept={TRANSCRIPT_ACCEPT}
              onChange={(event) => setTranscriptFile(event.currentTarget.files?.[0] ?? null)}
            />
            {transcriptFile && (
              <p className="upload-hint">Transcript file selected — will be parsed for timestamps.</p>
            )}
            <button type="submit" disabled={!canUploadTranscript}>
              <Upload size={16} />
              Parse Transcript
            </button>
          </form>
        </section>
        )}

        <section className="panel controls" id="instructions">
          <div className="panel-title">
            <Scissors size={18} />
            <h2>Output Sections</h2>
          </div>
          <div className="section-grid">
            {outputSections.map((section) => (
              <div key={section.key} className="section-row">
                <input
                  aria-label={`${section.label} enabled`}
                  type="checkbox"
                  checked={analysis.sections[section.key].enabled}
                  onChange={(event) => updateSectionEnabled(section.key, event.target.checked)}
                />
                <span className="section-copy">
                  <strong>{section.label}</strong>
                  <small>
                    {formatDurationRange(
                      analysis.sections[section.key].duration_min_seconds,
                      analysis.sections[section.key].duration_max_seconds
                    )}
                  </small>
                </span>
                <span className="section-field">
                  <span>Min sec</span>
                  <input
                    aria-label={`${section.label} min seconds`}
                    min={1}
                    max={1800}
                    type="number"
                    value={analysis.sections[section.key].duration_min_seconds ?? ""}
                    onChange={(event) =>
                      updateSectionDuration(
                        section.key,
                        "duration_min_seconds",
                        event.target.value === "" ? null : Number(event.target.value)
                      )
                    }
                  />
                </span>
                <span className="section-field">
                  <span>Max sec</span>
                  <input
                    aria-label={`${section.label} max seconds`}
                    min={1}
                    max={1800}
                    type="number"
                    value={analysis.sections[section.key].duration_max_seconds ?? ""}
                    onChange={(event) =>
                      updateSectionDuration(
                        section.key,
                        "duration_max_seconds",
                        event.target.value === "" ? null : Number(event.target.value)
                      )
                    }
                  />
                </span>
                <span className="section-field">
                  <span>Count</span>
                  <input
                    aria-label={`${section.label} count`}
                    min={1}
                    max={10}
                    type="number"
                    value={analysis.sections[section.key].target_count}
                    onChange={(event) => updateSectionCount(section.key, Number(event.target.value))}
                  />
                </span>
              </div>
            ))}
          </div>
          <label>
            Optional direction
            <textarea
              value={analysis.custom_instructions ?? ""}
              onChange={(event) => setAnalysis({ ...analysis, custom_instructions: event.target.value })}
              placeholder="Focus on AI governance, avoid salesy outputs"
            />
          </label>
          <button className="analysis-run-button" onClick={analyzeEpisode} disabled={!canAnalyze}>
            <WandSparkles size={16} />
            Run Analysis
          </button>
          {visibleAnalysisEvent && (
            <div className={`analysis-progress ${visibleAnalysisEvent.level}`} aria-live="polite">
              <div className="analysis-progress-head">
                <strong>{analysisEventProgress(visibleAnalysisEvent)}%</strong>
                <span>
                  {visibleAnalysisEvent.data?.section_label != null
                    ? String(visibleAnalysisEvent.data.section_label)
                    : visibleAnalysisEvent.message}
                </span>
              </div>
              <div
                className="analysis-progress-track"
                aria-label={`Analysis progress ${analysisEventProgress(visibleAnalysisEvent)}%`}
              >
                <span style={{ width: `${analysisEventProgress(visibleAnalysisEvent)}%` }} />
              </div>
              {visibleAnalysisEvent.data?.section_label != null && (
                <span className="analysis-progress-sub">{visibleAnalysisEvent.message}</span>
              )}
            </div>
          )}
        </section>

        {showOutputReview && (
        <section className="panel board" id="board">
          <div className="board-head">
            <div className="panel-title">
              <Filter size={18} />
              <h2>Outputs</h2>
              {selectedEpisode.media_analysis_status === "running" && (
                <span className="media-analysis-badge running" title="Snapping clip boundaries to silence and scene edges">
                  Refining boundaries…
                </span>
              )}
              {selectedEpisode.media_analysis_status === "completed" && (
                <span className="media-analysis-badge completed" title="Clip boundaries refined using silence and scene detection">
                  Boundaries refined
                </span>
              )}
            </div>
            <div className="filters">
              <ThemedDropdown
                label="Section"
                value={sectionFilter}
                options={[
                  { value: "", label: "All sections" },
                  ...outputSections.map((section) => ({
                    value: section.targetPlatform,
                    label: section.label
                  }))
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
                <div className="section-output-title">{section.label}</div>
                {section.items.map((clip, index) => (
                  <button
                    key={clip.id}
                    className={`clip-row ${selectedClip?.id === clip.id ? "active" : ""}`}
                    onClick={() => setSelectedClipId(clip.id)}
                  >
                    <span className="output-number">{index + 1}</span>
                    <span>
                      <strong>{clipLabel(clip)}</strong>
                      <small>
                        {formatTime(clip.start_seconds)}-{formatTime(clip.end_seconds)} ·{" "}
                        {Math.round(clip.duration_seconds)}s · {clip.status}
                      </small>
                    </span>
                  </button>
                ))}
              </div>
            ))}
            {!clips.length && <div className="empty">No outputs yet</div>}
          </div>
        </section>
        )}

        {showOutputReview && (
        <section className="panel detail">
          {selectedClip ? (
            <>
              <div className="detail-head">
                <div>
                  <span className="eyebrow">
                    <Clock3 size={14} />
                    {selectedClip.status}
                  </span>
                  <h2>{clipLabel(selectedClip)}</h2>
                  <p>
                    {formatTime(selectedClip.start_seconds)}-{formatTime(selectedClip.end_seconds)}
                  </p>
                </div>
              </div>
              <p className="excerpt">{selectedClip.excerpt}</p>
              <p className="reasoning">{selectedClip.reasoning}</p>

              <div className="metadata-tabs">
                {selectedClip.metadata.map((item, index) => (
                  <article key={`${selectedClip.id}-metadata-${index}`} className="metadata-card">
                    <strong>{sectionLabel(selectedClip.target_platform)}</strong>
                    <h3>{item.title}</h3>
                    <p>{item.caption}</p>
                    <small>{item.hashtags.join(" ")}</small>
                  </article>
                ))}
              </div>

              <div className="keyword-panel">
                <div className="keyword-panel-head">
                  <div className="section-kicker">
                    <Tags size={15} />
                    YouTube keywords
                  </div>
                  <button
                    className="secondary"
                    onClick={() => suggestKeywords(selectedClip)}
                    disabled={Boolean(busy)}
                  >
                    {busy === "Keywords" ? (
                      <>
                        <Loader2 size={16} className="spin" />
                        Suggesting
                      </>
                    ) : (
                      <>
                        <Tags size={16} />
                        Suggest
                      </>
                    )}
                  </button>
                </div>
                {keywordError && (
                  <p className="render-error" role="alert">
                    {keywordError}
                  </p>
                )}
                {keywordSuggestions && (
                  <div className="keyword-results">
                    <div className="keyword-source-row">
                      <span className={`keyword-source ${keywordSuggestions.source}`}>
                        {keywordSuggestions.source}
                      </span>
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
                              {item.term}
                              <small>{Math.round(item.score * 100)}%</small>
                            </span>
                          ))}
                        </div>
                      </div>
                      <div>
                        <strong>YouTube tags</strong>
                        <div className="keyword-chip-grid compact">
                          {keywordSuggestions.youtube_tags.map((tag) => (
                            <span key={tag} className="keyword-chip secondary-chip">
                              {tag}
                            </span>
                          ))}
                        </div>
                      </div>
                      <div>
                        <strong>Hashtags</strong>
                        <div className="keyword-chip-grid compact">
                          {keywordSuggestions.hashtags.map((tag) => (
                            <span key={tag} className="keyword-chip hashtag-chip">
                              {tag}
                            </span>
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
                  <p className="render-hint">Upload a video or audio asset before rendering outputs.</p>
                )}
                <div className="toggle-grid">
                  {renderOptions.map(([key, label]) => (
                    <label key={key}>
                      <input
                        type="checkbox"
                        checked={renderTypes.includes(key)}
                        onChange={(event) => updateRenderType(key, event.target.checked)}
                      />
                      {label}
                    </label>
                  ))}
                </div>
              </div>

              <div className="actions">
                <button onClick={() => setClipStatus(selectedClip, "approved")} disabled={Boolean(busy)}>
                  <CheckCircle2 size={16} />
                  Approve
                </button>
                <button className="danger" onClick={() => setClipStatus(selectedClip, "rejected")} disabled={Boolean(busy)}>
                  <XCircle size={16} />
                  Reject
                </button>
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
                    <>
                      <Loader2 size={16} className="spin" />
                      {selectedEpisode.media_analysis_status === "running"
                        ? "Refining boundaries…"
                        : "Rendering…"}
                    </>
                  ) : (
                    <>
                      <Play size={16} />
                      Render
                    </>
                  )}
                </button>
              </div>

              {renderError && (
                <p className="render-error" role="alert">
                  {renderError}
                </p>
              )}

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
                        <video
                          className="render-preview"
                          controls
                          preload="metadata"
                          src={api.streamRenderUrl(rendered.id)}
                        />
                      ) : (
                        <audio
                          className="render-preview"
                          controls
                          preload="metadata"
                          src={api.streamRenderUrl(rendered.id)}
                        />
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
            </>
          ) : (
            <div className="empty">Select an output</div>
          )}
        </section>
        )}
      </div>
    </>
  );
}
