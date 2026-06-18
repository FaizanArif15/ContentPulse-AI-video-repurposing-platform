import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import {
  Clock3,
  FileText,
  LockKeyhole,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  KeyRound,
  Radio,
  Save,
  Settings,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserRound,
  XCircle
} from "lucide-react";
import aidxLogo from "./assets/aidx-logo.png";
import { DashboardOverview } from "./components/DashboardOverview";
import { EpisodeWorkspace } from "./components/EpisodeWorkspace";
import { ApiError, api } from "./lib/api";
import {
  DEFAULT_SECTION_COUNT,
  clipLabel,
  defaultAnalysisSections,
  emptyContext,
  isTerminalAnalysisEvent,
  outputSections
} from "./lib/workspaceConfig";
import type {
  AiProvider,
  AiProviderStatus,
  AnalysisEvent,
  AnalysisPayload,
  AnalysisSectionKey,
  AuthSession,
  Clip,
  DashboardStats,
  Episode,
  KeywordSuggestionResponse,
  RenderedClip,
  ShowProfile
} from "./types";

const AUTH_STORAGE_KEY = "aurora-prism:auth-session";
const SHOW_PROFILE_SEEN_KEY = "aurora-prism:show-profile-seen";
const MIN_SIGNUP_PASSWORD_LENGTH = 8;
const APP_PATH = "/app";
const LOGIN_PATH = "/auth/login";
const SIGNUP_PATH = "/auth/signup";

const DEFAULT_AI_PROVIDER: AnalysisPayload["ai_provider"] = "openai";

const statusActionLabels: Record<string, string> = {
  approved: "Approve output",
  rejected: "Reject output"
};

export default function App() {
  const [authSession, setAuthSession] = useState<AuthSession | null>(() => readStoredAuthSession());
  const [authChecked, setAuthChecked] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "signup">(() => initialAuthMode());
  const [loginForm, setLoginForm] = useState({ username: "", password: "" });
  const [signupForm, setSignupForm] = useState({
    username: "",
    display_name: "",
    password: "",
    confirmPassword: ""
  });
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsForm, setSettingsForm] = useState({
    username: "",
    display_name: "",
    currentPassword: "",
    newPassword: "",
    confirmPassword: ""
  });
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [settingsMessage, setSettingsMessage] = useState("");
  const [settingsTone, setSettingsTone] = useState<"success" | "error">("success");
  const [showProfile, setShowProfile] = useState<ShowProfile>({});
  const [showProfileBusy, setShowProfileBusy] = useState(false);
  const [showProfileMessage, setShowProfileMessage] = useState("");
  const [showProfileTone, setShowProfileTone] = useState<"success" | "error">("success");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [episodeDeleteTarget, setEpisodeDeleteTarget] = useState<Episode | null>(null);
  const [episodeDeleteError, setEpisodeDeleteError] = useState("");
  const [clipDeleteTarget, setClipDeleteTarget] = useState<Clip | null>(null);
  const [clipDeleteError, setClipDeleteError] = useState("");
  const [episodeDetailsOpen, setEpisodeDetailsOpen] = useState(false);
  const [episodeDetailsBusy, setEpisodeDetailsBusy] = useState(false);
  const [episodeDetailsMessage, setEpisodeDetailsMessage] = useState("");
  const [episodeDetailsTone, setEpisodeDetailsTone] = useState<"success" | "error">("success");
  const [episodeDetailsForm, setEpisodeDetailsForm] = useState({
    title: "",
    recording_date: ""
  });
  const [episodeTitleForm, setEpisodeTitleForm] = useState("");
  const [loginError, setLoginError] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [dashboardStats, setDashboardStats] = useState<DashboardStats | null>(null);
  const [selectedEpisodeId, setSelectedEpisodeId] = useState("");
  const [outputReviewEpisodeIds, setOutputReviewEpisodeIds] = useState<Set<string>>(() => new Set());
  const [clips, setClips] = useState<Clip[]>([]);
  const [selectedClipId, setSelectedClipId] = useState("");
  const [busy, setBusy] = useState("");
  const [analysisEvent, setAnalysisEvent] = useState<AnalysisEvent | null>(null);
  const [sectionEvents, setSectionEvents] = useState<Record<string, AnalysisEvent>>({});
  const [transcriptionEvent, setTranscriptionEvent] = useState<AnalysisEvent | null>(null);
  const [transcriptionAssetType, setTranscriptionAssetType] = useState<"audio" | "video" | null>(null);
  const analysisEventSourceRef = useRef<EventSource | null>(null);
  const analysisEventStartedAtRef = useRef("");
  const transcriptionEventSourceRef = useRef<EventSource | null>(null);
  const transcriptionEventStartedAtRef = useRef("");
  const [contextForm, setContextForm] = useState(emptyContext);
  const [transcriptText, setTranscriptText] = useState("");
  const [transcriptFile, setTranscriptFile] = useState<File | null>(null);
  const [audioAssetFile, setAudioAssetFile] = useState<File | null>(null);
  const [videoAssetFile, setVideoAssetFile] = useState<File | null>(null);
  const [documentFiles, setDocumentFiles] = useState<File[]>([]);
  const [documentInputKey, setDocumentInputKey] = useState(0);
  type UploadState = "idle" | "uploading" | "done" | "error";
  type AssetInfo = { id: string; asset_type: string; filename: string };
  const [existingAssets, setExistingAssets] = useState<AssetInfo[]>([]);
  const [audioUploadState, setAudioUploadState] = useState<UploadState>("idle");
  const [videoUploadState, setVideoUploadState] = useState<UploadState>("idle");
  const [docsUploadState, setDocsUploadState] = useState<UploadState>("idle");
  const [transcriptUploadState, setTranscriptUploadState] = useState<UploadState>("idle");
  const [renderTypes, setRenderTypes] = useState<string[]>([]);
  const [renderError, setRenderError] = useState("");
  const [keywordSuggestions, setKeywordSuggestions] = useState<KeywordSuggestionResponse | null>(null);
  const [keywordError, setKeywordError] = useState("");
  const [sectionFilter, setSectionFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [aiProvider, setAiProvider] = useState<AiProvider>(DEFAULT_AI_PROVIDER);
  const [analysis, setAnalysis] = useState<AnalysisPayload>({
    ai_provider: DEFAULT_AI_PROVIDER,
    custom_instructions: "",
    sections: defaultAnalysisSections()
  });

  useEffect(() => {
    if (!authSession) {
      api.setAuthToken("");
      setAuthChecked(true);
      return;
    }

    let active = true;
    api.setAuthToken(authSession.access_token);
    setAuthChecked(false);
    api.me()
      .then((user) => {
        if (!active) return;
        const verifiedSession = { ...authSession, user };
        storeAuthSession(verifiedSession);
        setAuthSession(verifiedSession);
        setAuthChecked(true);
        loadAiProviders();
        loadEpisodes();
        loadStats();
        loadShowProfile();
      })
      .catch((error) => {
        if (!active) return;
        handleAuthFailure(error);
        setAuthChecked(true);
      });

    return () => {
      active = false;
    };
  }, [authSession?.access_token]);

  useEffect(() => {
    if (!authChecked) return;
    if (authSession) {
      if (isAuthPath()) replaceBrowserPath(APP_PATH);
      return;
    }
    replaceBrowserPath(authMode === "signup" ? SIGNUP_PATH : LOGIN_PATH);
  }, [authChecked, authSession?.access_token, authMode]);

  useEffect(() => {
    if (!authSession) return;
    setSettingsForm((current) => ({
      ...current,
      username: authSession.user.username,
      display_name: authSession.user.display_name
    }));
  }, [authSession?.user.id, authSession?.user.username, authSession?.user.display_name]);

  useEffect(() => {
    if (authSession && selectedEpisodeId) {
      loadClips();
      loadAssets();
    }
  }, [authSession?.access_token, selectedEpisodeId, sectionFilter, statusFilter]);

  useEffect(() => {
    return () => {
      closeAnalysisEventStream();
      closeTranscriptionEventStream();
    };
  }, []);

  useEffect(() => {
    closeAnalysisEventStream();
    closeTranscriptionEventStream();
    setAnalysisEvent(null);
    setSectionEvents({});
    setTranscriptionEvent(null);
    setTranscriptText("");
    setTranscriptFile(null);
    setAudioAssetFile(null);
    setVideoAssetFile(null);
    setDocumentFiles([]);
    setDocumentInputKey((key) => key + 1);
    setAudioUploadState("idle");
    setVideoUploadState("idle");
    setDocsUploadState("idle");
    setTranscriptUploadState("idle");
  }, [selectedEpisodeId]);

  const selectedEpisode = useMemo(
    () => episodes.find((episode) => episode.id === selectedEpisodeId),
    [episodes, selectedEpisodeId]
  );

  // Reconnect transcription SSE when navigating to an episode with transcription in progress
  useEffect(() => {
    if (!selectedEpisode || selectedEpisode.transcription_status !== "processing") return;
    if (transcriptionEventSourceRef.current) return;
    const assetType = selectedEpisode.media_asset_count > 0 ? "video" : "audio";
    startTranscriptionEventStream(selectedEpisode.id, assetType);
  }, [selectedEpisode?.id, selectedEpisode?.transcription_status]);

  // Re-populate episode title/details form when the selected episode changes.
  useEffect(() => {
    if (!selectedEpisode) {
      setEpisodeDetailsForm({ title: "", recording_date: "" });
      setEpisodeTitleForm("");
      setEpisodeDetailsMessage("");
      return;
    }
    setEpisodeDetailsForm({
      title: selectedEpisode.title,
      recording_date: selectedEpisode.recording_date ?? ""
    });
    setEpisodeTitleForm(selectedEpisode.title);
    setEpisodeDetailsMessage("");
  }, [selectedEpisode?.id, selectedEpisode?.title, selectedEpisode?.recording_date]);

  // Re-populate context form only when the episode ID changes (not on every data refresh).
  useEffect(() => {
    if (!selectedEpisode) {
      setContextForm(emptyContext);
      return;
    }
    setContextForm({
      host_name: selectedEpisode.context?.host_name ?? "",
      guest_name: selectedEpisode.context?.guest_name ?? "",
      guest_role: selectedEpisode.context?.guest_role ?? "",
      guest_company: selectedEpisode.context?.guest_company ?? "",
      icp: selectedEpisode.context?.icp ?? "",
      hot_topic: selectedEpisode.context?.hot_topic ?? "",
      episode_plan: selectedEpisode.context?.episode_plan ?? ""
    });
  }, [selectedEpisode?.id]);
  const selectedClip = useMemo(
    () => clips.find((clip) => clip.id === selectedClipId) ?? clips[0],
    [clips, selectedClipId]
  );
  useEffect(() => {
    setRenderError("");
    setKeywordError("");
    setKeywordSuggestions(null);
  }, [selectedClip?.id]);

  // Poll episode list while media refinement is running so the badge and
  // button label update automatically when it finishes.
  useEffect(() => {
    if (selectedEpisode?.media_analysis_status !== "running") return;
    const timer = setInterval(() => loadEpisodes(), 3000);
    return () => clearInterval(timer);
  }, [selectedEpisode?.media_analysis_status]);
  const approvedCount = clips.filter((clip) => clip.status === "approved").length;
  const rejectedCount = clips.filter((clip) => clip.status === "rejected").length;
  const groupedOutputs = outputSections
    .map((section) => ({
      ...section,
      items: clips.filter((clip) => clip.target_platform === section.targetPlatform)
    }))
    .filter((section) => section.items.length > 0);
  const hasAnyContent = Boolean(
    selectedEpisode?.transcript_segment_count ||
    selectedEpisode?.whisperx_segment_count
  );
  const hasMediaAsset = Boolean(selectedEpisode?.media_asset_count);
  const isTranscribing = Boolean(
    transcriptionEvent?.episode_id === selectedEpisodeId &&
    !isTerminalAnalysisEvent(transcriptionEvent)
  );
  const hasSelectedOutputSection = Object.values(analysis.sections).some((section) => section.enabled);
  const whisperxDuration = selectedEpisode?.whisperx_duration_seconds ?? null;
  const hasSectionDurationWarning = Boolean(
    whisperxDuration !== null &&
      outputSections.some((section) => {
        const config = analysis.sections[section.key];
        if (!config.enabled) return false;
        const minSeconds = config.duration_min_seconds ?? section.defaultMinSeconds;
        const maxSeconds = config.duration_max_seconds ?? section.defaultMaxSeconds;
        return whisperxDuration < minSeconds || whisperxDuration < maxSeconds;
      })
  );
  const canAnalyze = Boolean(
    selectedEpisodeId &&
      hasAnyContent &&
      hasSelectedOutputSection &&
      !hasSectionDurationWarning &&
      !busy &&
      !isTranscribing
  );
  const canUploadTranscript = Boolean(selectedEpisodeId && !busy && (transcriptFile || transcriptText.trim()));
  const canUploadDocuments = Boolean(selectedEpisodeId && !busy && documentFiles.length);
  const visibleAnalysisEvent = analysisEvent?.episode_id === selectedEpisodeId ? analysisEvent : null;
  const hasActiveEpisode = Boolean(selectedEpisode);
  const showOutputReview = Boolean(
    selectedEpisodeId &&
      (outputReviewEpisodeIds.has(selectedEpisodeId) || (selectedEpisode?.clip_count ?? 0) > 0)
  );

  async function login(event: FormEvent) {
    event.preventDefault();
    setLoggingIn(true);
    setLoginError("");
    try {
      const session = await api.login(loginForm);
      applyAuthSession(session);
      setLoginForm((current) => ({ ...current, password: "" }));
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Unable to sign in");
    } finally {
      setLoggingIn(false);
    }
  }

  async function signup(event: FormEvent) {
    event.preventDefault();
    setLoggingIn(true);
    setLoginError("");
    if (signupForm.password !== signupForm.confirmPassword) {
      setLoginError("Passwords do not match");
      setLoggingIn(false);
      return;
    }
    if (signupForm.password.length < MIN_SIGNUP_PASSWORD_LENGTH) {
      setLoginError(`Password must be at least ${MIN_SIGNUP_PASSWORD_LENGTH} characters.`);
      setLoggingIn(false);
      return;
    }
    try {
      const session = await api.signup({
        username: signupForm.username.trim(),
        display_name: signupForm.display_name.trim(),
        password: signupForm.password
      });
      applyAuthSession(session);
      setSignupForm({ username: "", display_name: "", password: "", confirmPassword: "" });
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Unable to create account");
    } finally {
      setLoggingIn(false);
    }
  }

  function applyAuthSession(session: AuthSession) {
    api.setAuthToken(session.access_token);
    storeAuthSession(session);
    setAuthSession(session);
  }

  function openSettings() {
    if (!authSession) return;
    setSettingsForm({
      username: authSession.user.username,
      display_name: authSession.user.display_name,
      currentPassword: "",
      newPassword: "",
      confirmPassword: ""
    });
    setSettingsMessage("");
    setSettingsOpen(true);
  }

  function openEpisodeDetails() {
    if (!selectedEpisode) return;
    setEpisodeDetailsForm({
      title: episodeTitleForm.trim() || selectedEpisode.title,
      recording_date: selectedEpisode.recording_date ?? ""
    });
    setEpisodeDetailsTone("success");
    setEpisodeDetailsMessage("");
    setEpisodeDetailsOpen(true);
  }

  async function saveSettings(event: FormEvent) {
    event.preventDefault();
    setSettingsBusy(true);
    setSettingsMessage("");
    if (settingsForm.newPassword || settingsForm.currentPassword || settingsForm.confirmPassword) {
      if (!settingsForm.currentPassword) {
        setSettingsTone("error");
        setSettingsMessage("Current password is required.");
        setSettingsBusy(false);
        return;
      }
      if (settingsForm.newPassword.length < MIN_SIGNUP_PASSWORD_LENGTH) {
        setSettingsTone("error");
        setSettingsMessage(`New password must be at least ${MIN_SIGNUP_PASSWORD_LENGTH} characters.`);
        setSettingsBusy(false);
        return;
      }
      if (settingsForm.newPassword !== settingsForm.confirmPassword) {
        setSettingsTone("error");
        setSettingsMessage("New passwords do not match.");
        setSettingsBusy(false);
        return;
      }
    }

    try {
      const session = await api.updateProfile({
        username: settingsForm.username.trim(),
        display_name: settingsForm.display_name.trim(),
        ...(settingsForm.newPassword
          ? {
              current_password: settingsForm.currentPassword,
              new_password: settingsForm.newPassword
            }
          : {})
      });
      applyAuthSession(session);
      setSettingsForm((current) => ({
        ...current,
        currentPassword: "",
        newPassword: "",
        confirmPassword: ""
      }));
      setSettingsTone("success");
      setSettingsMessage("Settings saved.");
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setSettingsTone("error");
      setSettingsMessage(error instanceof Error ? error.message : "Unable to save settings");
    } finally {
      setSettingsBusy(false);
    }
  }

  async function logout() {
    try {
      await api.logout();
    } catch {
      // The local session should still be cleared if the server token has expired.
    } finally {
      clearSessionState();
      setLoginError("");
    }
  }

  function handleAuthFailure(error: unknown) {
    if (error instanceof ApiError && error.status === 401) {
      clearSessionState();
      setLoginError("Your session expired. Sign in again.");
      return true;
    }
    return false;
  }

  function clearSessionState() {
    api.setAuthToken("");
    clearStoredAuthSession();
    setAuthSession(null);
    setEpisodes([]);
    setSelectedEpisodeId("");
    setClips([]);
    setSelectedClipId("");
    closeAnalysisEventStream();
    closeTranscriptionEventStream();
    setAnalysisEvent(null);
    setTranscriptionEvent(null);
    setAiProvider(DEFAULT_AI_PROVIDER);
    setBusy("");
  }

  function showDashboard() {
    setSelectedEpisodeId("");
    setClips([]);
    setSelectedClipId("");
    setEpisodeDeleteTarget(null);
    setEpisodeDetailsOpen(false);
    closeAnalysisEventStream();
    closeTranscriptionEventStream();
    setAnalysisEvent(null);
    setTranscriptionEvent(null);
  }

  async function run<T>(
    label: string,
    action: () => Promise<T>,
    done?: (result: T) => void | Promise<void>
  ) {
    setBusy(label);
    try {
      const result = await action();
      await done?.(result);
    } catch (error) {
      if (handleAuthFailure(error)) return;
      console.error(error instanceof Error ? error.message : "Something went wrong");
    } finally {
      setBusy("");
    }
  }

  function closeAnalysisEventStream() {
    analysisEventSourceRef.current?.close();
    analysisEventSourceRef.current = null;
  }

  function closeTranscriptionEventStream() {
    transcriptionEventSourceRef.current?.close();
    transcriptionEventSourceRef.current = null;
  }

  function startTranscriptionEventStream(episodeId: string, assetType: "audio" | "video" = "audio") {
    const startedAt = new Date().toISOString();
    transcriptionEventStartedAtRef.current = startedAt;
    setTranscriptionAssetType(assetType);
    closeTranscriptionEventStream();
    setTranscriptionEvent({
      id: Date.now(),
      episode_id: episodeId,
      event_type: "transcription.started",
      message: "Uploading — transcription will start automatically",
      level: "info",
      progress: 5,
      data: {},
      created_at: startedAt,
    });

    const source = new EventSource(api.analysisEventsUrl(episodeId));
    transcriptionEventSourceRef.current = source;
    source.addEventListener("analysis", (event) => {
      try {
        const parsed = JSON.parse(event.data) as AnalysisEvent;
        if (
          parsed.episode_id !== episodeId ||
          !parsed.event_type.startsWith("transcription.") ||
          isBeforeIsoTime(parsed.created_at, transcriptionEventStartedAtRef.current)
        ) {
          return;
        }
        setTranscriptionEvent(parsed);
        if (isTerminalAnalysisEvent(parsed)) {
          source.close();
          if (transcriptionEventSourceRef.current === source) {
            transcriptionEventSourceRef.current = null;
          }
          loadEpisodes();
        }
      } catch {
        // ignore malformed payloads
      }
    });
    source.onerror = () => {
      if (transcriptionEventSourceRef.current !== source) return;
      source.close();
      transcriptionEventSourceRef.current = null;
    };
  }

  function startAnalysisEventStream(episodeId: string) {
    const startedAt = new Date().toISOString();
    analysisEventStartedAtRef.current = startedAt;
    closeAnalysisEventStream();
    setAnalysisEvent({
      id: Date.now(),
      episode_id: episodeId,
      event_type: "analysis.connecting",
      message: "Starting analysis",
      level: "info",
      progress: 0,
      data: {},
      created_at: startedAt
    });

    const source = new EventSource(api.analysisEventsUrl(episodeId, startedAt));
    analysisEventSourceRef.current = source;
    source.addEventListener("analysis", (event) => {
      try {
        const parsed = JSON.parse(event.data) as AnalysisEvent;
        if (
          parsed.episode_id !== episodeId ||
          isBeforeIsoTime(parsed.created_at, analysisEventStartedAtRef.current)
        ) {
          return;
        }
        setAnalysisEvent(parsed);
        // Track per-section events so each platform bar updates independently
        const sectionKey = parsed.data?.section as string | undefined;
        if (sectionKey) {
          setSectionEvents((prev) => ({ ...prev, [sectionKey]: parsed }));
        }
        if (isTerminalAnalysisEvent(parsed)) {
          source.close();
          if (analysisEventSourceRef.current === source) {
            analysisEventSourceRef.current = null;
          }
        }
      } catch {
        // Ignore malformed stream payloads without interrupting analysis.
      }
    });
    source.onerror = () => {
      if (analysisEventSourceRef.current !== source) return;
      source.close();
      analysisEventSourceRef.current = null;
      setAnalysisEvent((current) => {
        if (!current || isTerminalAnalysisEvent(current)) return current;
        return {
          ...current,
          event_type: "analysis.stream_error",
          message: "Analysis progress stream disconnected",
          level: "error"
        };
      });
    };
  }

  async function loadEpisodes() {
    try {
      const data = await api.episodes();
      setEpisodes(data);
      setSelectedEpisodeId((current) =>
        current && data.some((episode) => episode.id === current) ? current : ""
      );
    } catch (error) {
      if (handleAuthFailure(error)) return;
      console.error(error instanceof Error ? error.message : "Unable to load episodes");
    }
  }

  async function loadStats() {
    try {
      const data = await api.stats();
      setDashboardStats(data);
    } catch (error) {
      if (handleAuthFailure(error)) return;
      console.error(error instanceof Error ? error.message : "Unable to load stats");
    }
  }

  async function loadShowProfile() {
    try {
      const profile = await api.getShowProfile();
      setShowProfile(profile);
      if (!window.localStorage.getItem(SHOW_PROFILE_SEEN_KEY)) {
        setSettingsOpen(true);
      }
    } catch (error) {
      if (handleAuthFailure(error)) return;
      console.error(error instanceof Error ? error.message : "Unable to load show profile");
    }
  }

  function dismissSettings() {
    window.localStorage.setItem(SHOW_PROFILE_SEEN_KEY, "1");
    setSettingsOpen(false);
  }

  async function saveShowProfile(event: FormEvent) {
    event.preventDefault();
    setShowProfileBusy(true);
    setShowProfileMessage("");
    try {
      const updated = await api.updateShowProfile(showProfile);
      setShowProfile(updated);
      window.localStorage.setItem(SHOW_PROFILE_SEEN_KEY, "1");
      setShowProfileTone("success");
      setShowProfileMessage("Show profile saved.");
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setShowProfileTone("error");
      setShowProfileMessage(error instanceof Error ? error.message : "Unable to save show profile");
    } finally {
      setShowProfileBusy(false);
    }
  }

  async function loadAiProviders() {
    try {
      const status = await api.aiProviders();
      const provider = resolveAiProvider(status);
      setAiProvider(provider);
      setAnalysis((current) => ({ ...current, ai_provider: provider }));
    } catch (error) {
      if (handleAuthFailure(error)) return;
      console.error(error instanceof Error ? error.message : "Unable to load AI provider status");
    }
  }

  function resolveAiProvider(status: AiProviderStatus): AiProvider {
    // Always trust the backend — default_provider is already resolved from .env
    return (status.default_provider as AiProvider) ?? DEFAULT_AI_PROVIDER;
  }

  function mergeEpisode(updatedEpisode: Episode) {
    setEpisodes((current) =>
      current.map((episode) => (episode.id === updatedEpisode.id ? updatedEpisode : episode))
    );
  }

  function deleteEpisode(episode: Episode) {
    setEpisodeDeleteError("");
    setEpisodeDeleteTarget(episode);
  }

  async function confirmDeleteEpisode() {
    if (!episodeDeleteTarget) return;
    const episode = episodeDeleteTarget;

    setBusy("Delete episode");
    setEpisodeDeleteError("");
    try {
      await api.deleteEpisode(episode.id);
      void loadStats();
      setEpisodeDeleteTarget(null);
      setOutputReviewEpisodeIds((current) => {
        const next = new Set(current);
        next.delete(episode.id);
        return next;
      });
      setEpisodes((current) => {
        const next = current.filter((item) => item.id !== episode.id);
        if (selectedEpisodeId === episode.id) {
          setSelectedEpisodeId("");
          setClips([]);
          setSelectedClipId("");
        }
        return next;
      });
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setEpisodeDeleteError(error instanceof Error ? error.message : "Unable to delete episode");
    } finally {
      setBusy("");
    }
  }

  async function loadClips() {
    if (!selectedEpisodeId) return;
    try {
      const data = await api.clips(selectedEpisodeId, { target_platform: sectionFilter, status: statusFilter });
      setClips(data);
      setSelectedClipId((current) => (data.some((clip) => clip.id === current) ? current : data[0]?.id ?? ""));
    } catch (error) {
      if (handleAuthFailure(error)) return;
      console.error(error instanceof Error ? error.message : "Unable to load outputs");
    }
  }

  async function loadAssets() {
    if (!selectedEpisodeId) return;
    try {
      const data = await api.listAssets(selectedEpisodeId);
      setExistingAssets(data);
      // Reflect already-uploaded states
      if (data.some((a) => a.asset_type === "audio")) setAudioUploadState("done");
      if (data.some((a) => a.asset_type === "video")) setVideoUploadState("done");
    } catch {
      // non-fatal
    }
  }

  async function deleteAssetById(assetId: string) {
    try {
      await api.deleteAsset(assetId);
      setExistingAssets((current) => {
        const remaining = current.filter((a) => a.id !== assetId);
        if (!remaining.some((a) => a.asset_type === "audio")) setAudioUploadState("idle");
        if (!remaining.some((a) => a.asset_type === "video")) setVideoUploadState("idle");
        return remaining;
      });
      await loadEpisodes();
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setRenderError(error instanceof Error ? error.message : "Unable to delete asset");
    }
  }

  function mergeClip(updatedClip: Clip) {
    setClips((current) =>
      current.map((clip) => (clip.id === updatedClip.id ? updatedClip : clip))
    );
    setSelectedClipId(updatedClip.id);
  }

  function mergeRenderedClips(clip: Clip, renderedClips: RenderedClip[]) {
    setClips((current) =>
      current.map((item) =>
        item.id === clip.id
          ? { ...item, rendered_clips: [...item.rendered_clips, ...renderedClips] }
          : item
      )
    );
    setSelectedClipId(clip.id);
  }

  function updateSectionEnabled(section: AnalysisSectionKey, enabled: boolean) {
    setAnalysis((current) => {
      const nextSections = {
        ...current.sections,
        [section]: { ...current.sections[section], enabled }
      };
      return { ...current, sections: nextSections };
    });
  }

  function updateSectionCount(section: AnalysisSectionKey, value: number) {
    setAnalysis((current) => {
      const targetCount = Math.min(10, Math.max(1, Number.isFinite(value) ? value : DEFAULT_SECTION_COUNT));
      return {
        ...current,
        sections: {
          ...current.sections,
          [section]: { ...current.sections[section], target_count: targetCount }
        }
      };
    });
  }

  function updateSectionDuration(
    section: AnalysisSectionKey,
    field: "duration_min_seconds" | "duration_max_seconds",
    value: number | null
  ) {
    setAnalysis((current) => {
      // Clearing min defaults to 1; clearing max is allowed (no upper bound)
      let nextValue: number | null;
      if (value === null || !Number.isFinite(value)) {
        nextValue = field === "duration_min_seconds" ? 1 : null;
      } else {
        nextValue = Math.min(1800, Math.max(1, value));
      }
      const nextSection = { ...current.sections[section], [field]: nextValue };
      // Keep min <= max when both are set
      if (
        nextSection.duration_min_seconds !== null &&
        nextSection.duration_max_seconds !== null &&
        nextSection.duration_min_seconds > nextSection.duration_max_seconds
      ) {
        if (field === "duration_min_seconds") {
          // min raised above max → push max up
          nextSection.duration_max_seconds = nextSection.duration_min_seconds;
        } else {
          // max lowered below min → pull min down
          nextSection.duration_min_seconds = nextSection.duration_max_seconds;
        }
      }
      return {
        ...current,
        sections: {
          ...current.sections,
          [section]: nextSection
        }
      };
    });
  }

  function updateRenderType(renderType: string, enabled: boolean) {
    setRenderTypes((current) => {
      return enabled
        ? Array.from(new Set([...current, renderType]))
        : current.filter((item) => item !== renderType);
    });
  }

  function createUntitledEpisode() {
    run("Episode", () => api.createEpisode({ title: "Untitled episode" }), (episode) => {
      setEpisodes((current) => [episode, ...current]);
      setSelectedEpisodeId(episode.id);
    });
  }

  async function saveEpisodeDetails(event: FormEvent) {
    event.preventDefault();
    if (!selectedEpisodeId) return;
    setEpisodeDetailsBusy(true);
    setEpisodeDetailsMessage("");
    try {
      const updated = await api.updateEpisode(selectedEpisodeId, {
        title: episodeDetailsForm.title.trim() || "Untitled episode",
        recording_date: episodeDetailsForm.recording_date.trim() || null
      });
      mergeEpisode(updated);
      setEpisodeTitleForm(updated.title);
      setEpisodeDetailsTone("success");
      setEpisodeDetailsMessage("Episode details saved.");
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setEpisodeDetailsTone("error");
      setEpisodeDetailsMessage(error instanceof Error ? error.message : "Unable to save episode details");
    } finally {
      setEpisodeDetailsBusy(false);
    }
  }

  async function autoTitleEpisode() {
    if (!selectedEpisodeId) return;
    setEpisodeDetailsBusy(true);
    setEpisodeDetailsMessage("");
    try {
      const updated = await api.autoTitleEpisode(selectedEpisodeId, aiProvider);
      mergeEpisode(updated);
      setEpisodeDetailsForm((current) => ({ ...current, title: updated.title }));
      setEpisodeTitleForm(updated.title);
      setEpisodeDetailsTone("success");
      setEpisodeDetailsMessage("Episode title generated.");
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setEpisodeDetailsTone("error");
      setEpisodeDetailsMessage(error instanceof Error ? error.message : "Unable to generate title");
    } finally {
      setEpisodeDetailsBusy(false);
    }
  }

  function saveContext() {
    if (!selectedEpisodeId) return;
    const title = episodeTitleForm.trim() || "Untitled episode";
    run(
      "Context",
      async () => {
        if (selectedEpisode && title !== selectedEpisode.title) {
          await api.updateEpisode(selectedEpisodeId, { title });
        }
        await api.saveContext(selectedEpisodeId, contextForm);
      },
      loadEpisodes
    );
  }

  function uploadTranscript(event: FormEvent) {
    event.preventDefault();
    autoUploadTranscript(transcriptFile, transcriptText);
  }

  function autoUploadTranscript(file: File | null, text: string) {
    if (!selectedEpisodeId || (!file && !text.trim())) return;
    const form = new FormData();
    if (file) form.append("file", file);
    if (text.trim()) form.append("content", text);
    form.append("source_format", file ? file.name.split(".").pop() ?? "txt" : "txt");
    setTranscriptUploadState("uploading");
    run("Transcript", () => api.uploadTranscript(selectedEpisodeId, form), async () => {
      await Promise.all([loadEpisodes(), loadAssets()]);
      setTranscriptFile(null);
      setTranscriptText("");
      setTranscriptUploadState("idle");
    });
  }

  function uploadDocuments(event: FormEvent) {
    event.preventDefault();
  }

  async function autoUploadDocuments(files: File[]) {
    if (!selectedEpisodeId || !files.length) return;
    const episodeId = selectedEpisodeId;
    setDocsUploadState("uploading");
    try {
      for (const file of files) {
        const form = new FormData();
        form.append("file", file);
        form.append("asset_type", "guest_document");
        await api.uploadAsset(episodeId, form);
      }
      setDocsUploadState("done");
      await Promise.all([loadEpisodes(), loadAssets()]);
      setDocumentFiles([]);
      setDocumentInputKey((key) => key + 1);
    } catch {
      setDocsUploadState("error");
    }
  }

  function uploadAsset(event: FormEvent, assetType: "audio" | "video") {
    event.preventDefault();
  }

  async function autoUploadAsset(file: File, assetType: "audio" | "video") {
    if (!selectedEpisodeId) return;
    const episodeId = selectedEpisodeId;
    const setState = assetType === "audio" ? setAudioUploadState : setVideoUploadState;
    const form = new FormData();
    form.append("file", file);
    form.append("asset_type", assetType);
    setState("uploading");
    startTranscriptionEventStream(episodeId, assetType);
    try {
      await api.uploadAsset(episodeId, form);
      if (assetType === "audio") setAudioAssetFile(null);
      else setVideoAssetFile(null);
      setState("done");
      await Promise.all([loadEpisodes(), loadAssets()]);
    } catch {
      setState("error");
      closeTranscriptionEventStream();
    }
  }

  async function analyzeEpisode() {
    if (!selectedEpisodeId || !hasAnyContent || !hasSelectedOutputSection || hasSectionDurationWarning) return;
    const episodeId = selectedEpisodeId;
    setOutputReviewEpisodeIds((current) => new Set(current).add(episodeId));
    startAnalysisEventStream(episodeId);
    setBusy("Analysis");
    try {
      await api.analyze(episodeId, analysisPayload());
      await Promise.all([loadEpisodes(), loadClips(), loadStats()]);
    } catch (error) {
      if (handleAuthFailure(error)) return;
      closeAnalysisEventStream();
      setAnalysisEvent({
        id: Date.now(),
        episode_id: episodeId,
        event_type: "analysis.failed",
        message: error instanceof Error ? error.message : "Analysis failed",
        level: "error",
        progress: 100,
        data: {},
        created_at: new Date().toISOString()
      });
    } finally {
      setBusy("");
    }
  }

  function analysisPayload(): AnalysisPayload {
    return {
      ...analysis,
      ai_provider: aiProvider
    };
  }

  function setClipStatus(clip: Clip, status: string) {
    run(
      statusActionLabels[status] ?? "Update output",
      () => api.updateClipStatus(clip.id, status),
      async (updatedClip) => {
        mergeClip(updatedClip);
        await loadClips();
      }
    );
  }

  async function suggestKeywords(clip: Clip) {
    setBusy("Keywords");
    setKeywordError("");
    try {
      const suggestions = await api.keywordSuggestions(clip.id, {
        max_keywords: 12,
        max_videos: 8
      });
      setKeywordSuggestions(suggestions);
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setKeywordError(error instanceof Error ? error.message : "Unable to suggest keywords");
    } finally {
      setBusy("");
    }
  }

  function deleteOutput(clip: Clip) {
    setClipDeleteError("");
    setClipDeleteTarget(clip);
  }

  async function confirmDeleteOutput() {
    if (!clipDeleteTarget) return;
    const clip = clipDeleteTarget;

    setBusy("Delete output");
    setClipDeleteError("");
    try {
      await api.deleteClip(clip.id);
      setClipDeleteTarget(null);
      setClips((current) => current.filter((item) => item.id !== clip.id));
      if (selectedClipId === clip.id) {
        setSelectedClipId("");
      }
      await Promise.all([loadClips(), loadEpisodes()]);
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setClipDeleteError(error instanceof Error ? error.message : "Unable to delete output");
    } finally {
      setBusy("");
    }
  }

  async function renderClip(clip: Clip) {
    if (!hasMediaAsset || renderTypes.length === 0) {
      return;
    }
    setRenderError("");
    setBusy("Render");
    try {
      const renderedClips = await api.renderClip(clip.id, renderTypes);
      mergeRenderedClips(clip, renderedClips);
      await loadClips();
    } catch (error) {
      if (handleAuthFailure(error)) return;
      setRenderError(error instanceof Error ? error.message : "Unable to render output");
    } finally {
      setBusy("");
    }
  }

  function exportEpisode() {
    if (!selectedEpisodeId) return;
    run("Export", () => api.exportEpisode(selectedEpisodeId), (pack) => {
      if (pack.status === "completed") {
        window.open(api.downloadExportUrl(pack.id), "_blank");
      }
    });
  }

  if (!authChecked) {
    return (
      <main className="auth-screen">
        <section className="auth-card loading-card">
          <div className="brand large">
            <div className="brand-mark">
              <img src={aidxLogo} alt="AIDX" />
            </div>
            <div>
              <strong>AURORA PRISM</strong>
            </div>
          </div>
          <div className="status-line">Checking session</div>
        </section>
      </main>
    );
  }

  if (!authSession) {
    return (
      <main className="auth-screen">
        <section className="auth-card">
          <div className="brand large">
            <div className="brand-mark">
              <img src={aidxLogo} alt="AIDX" />
            </div>
            <div>
              <strong>AURORA PRISM</strong>
            </div>
          </div>

          <form className="login-form" onSubmit={authMode === "login" ? login : signup}>
            <div className="login-title">
              <ShieldCheck size={22} />
              <div>
                <h1>{authMode === "login" ? "Sign in" : "Create account"}</h1>
                <p>{authMode === "login" ? "Use your operator credentials." : "Create a workspace user."}</p>
              </div>
            </div>
            {authMode === "signup" && (
              <label>
                Display name
                <input
                  autoComplete="name"
                  value={signupForm.display_name}
                  onChange={(event) => setSignupForm({ ...signupForm, display_name: event.target.value })}
                />
              </label>
            )}
            <label>
              Username
              <input
                autoComplete="username"
                minLength={authMode === "signup" ? 3 : undefined}
                value={authMode === "login" ? loginForm.username : signupForm.username}
                onChange={(event) =>
                  authMode === "login"
                    ? setLoginForm({ ...loginForm, username: event.target.value })
                    : setSignupForm({ ...signupForm, username: event.target.value })
                }
              />
            </label>
            <label>
              Password
              <input
                autoComplete={authMode === "login" ? "current-password" : "new-password"}
                minLength={authMode === "signup" ? MIN_SIGNUP_PASSWORD_LENGTH : undefined}
                type="password"
                value={authMode === "login" ? loginForm.password : signupForm.password}
                onChange={(event) =>
                  authMode === "login"
                    ? setLoginForm({ ...loginForm, password: event.target.value })
                    : setSignupForm({ ...signupForm, password: event.target.value })
                }
              />
            </label>
            {authMode === "signup" && (
              <label>
                Confirm password
                <input
                  autoComplete="new-password"
                  minLength={MIN_SIGNUP_PASSWORD_LENGTH}
                  type="password"
                  value={signupForm.confirmPassword}
                  onChange={(event) => setSignupForm({ ...signupForm, confirmPassword: event.target.value })}
                />
              </label>
            )}
            {loginError && (
              <div className="status-line error" role="alert">
                {loginError}
              </div>
            )}
            <button
              type="submit"
              disabled={
                loggingIn ||
                (authMode === "login"
                  ? !loginForm.username || !loginForm.password
                  : !signupForm.username || !signupForm.password || !signupForm.confirmPassword)
              }
            >
              <LockKeyhole size={16} />
              {loggingIn ? "Working" : authMode === "login" ? "Sign in" : "Create account"}
            </button>
            <button
              className="link-button"
              type="button"
              onClick={() => {
                setAuthMode((current) => {
                  const next = current === "login" ? "signup" : "login";
                  replaceBrowserPath(next === "signup" ? SIGNUP_PATH : LOGIN_PATH);
                  return next;
                });
                setLoginError("");
              }}
            >
              {authMode === "login" ? "Create an account" : "Sign in instead"}
            </button>
          </form>
        </section>
      </main>
    );
  }

  return (
    <>
    <main className={`app-shell ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <aside className={`sidebar ${sidebarCollapsed ? "collapsed" : ""}`}>
        <div className="sidebar-top">
          {!sidebarCollapsed && (
            <button
              className="brand brand-button"
              onClick={showDashboard}
              type="button"
              aria-label="Show dashboard"
            >
              <div className="brand-mark">
                <img src={aidxLogo} alt="AIDX" />
              </div>
              <div>
                <strong>AURORA PRISM</strong>
              </div>
            </button>
          )}
          <button
            className="ghost icon-button sidebar-collapse-button"
            onClick={() => setSidebarCollapsed((current) => !current)}
            aria-label={sidebarCollapsed ? "Show sidebar" : "Hide sidebar"}
            title={sidebarCollapsed ? "Show sidebar" : "Hide sidebar"}
          >
            {sidebarCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
        </div>

        {sidebarCollapsed ? (
          <div className="collapsed-rail">
            <button
              className="sidebar-quick-create"
              onClick={createUntitledEpisode}
              disabled={Boolean(busy)}
              aria-label="Create new episode"
              title="Create new episode"
              data-tooltip="Create new episode"
            >
              <Plus size={22} strokeWidth={3} />
            </button>
          </div>
        ) : (
          <>
        <form
          className="sidebar-create"
          onSubmit={(event) => {
            event.preventDefault();
            createUntitledEpisode();
          }}
        >
          <button
            className="sidebar-create-button"
            type="submit"
            disabled={Boolean(busy)}
            aria-label="Create new episode"
            title="Create new episode"
            data-tooltip="Create new episode"
          >
            <Plus size={16} />
            <span>Create new episode</span>
          </button>
        </form>

        <section className="sidebar-history" aria-label="Episode history">
          <div className="sidebar-history-title">
            <strong>History</strong>
            <span>{episodes.length}</span>
          </div>
          <div className="episode-list">
            {episodes.map((episode) => (
              <article
                className={`episode-card ${episode.id === selectedEpisodeId ? "active" : ""}`}
                key={episode.id}
              >
                <button
                  className="episode-card-main"
                  onClick={() => setSelectedEpisodeId(episode.id)}
                  type="button"
                >
                  <strong>{episode.title}</strong>
                </button>
                <button
                  className="episode-delete-button"
                  disabled={Boolean(busy)}
                  onClick={() => deleteEpisode(episode)}
                  type="button"
                  aria-label={`Delete ${episode.title}`}
                  title="Delete history"
                >
                  <Trash2 size={15} />
                </button>
              </article>
            ))}
            {!episodes.length && <div className="sidebar-empty">No episode history</div>}
          </div>
        </section>

        <div className="profile-panel">
          <div className="profile-avatar">
            <UserRound size={18} />
          </div>
          <div>
            <strong
              className="profile-name-tooltip"
              aria-label={authSession.user.display_name}
              data-tooltip={authSession.user.display_name}
              tabIndex={0}
            >
              <span>{authSession.user.display_name}</span>
            </strong>
            <small>@{authSession.user.username}</small>
          </div>
          <button className="ghost icon-button" onClick={openSettings} aria-label="User settings" title="User settings">
            <Settings size={16} />
          </button>
          <button className="ghost icon-button" onClick={logout} aria-label="Log out" title="Log out">
            <LogOut size={16} />
          </button>
        </div>

          </>
        )}
      </aside>

      <section className={`workspace ${hasActiveEpisode ? "episode-workspace" : "dashboard-only"}`}>
        {!hasActiveEpisode && <DashboardOverview episodeCount={episodes.length} stats={dashboardStats} />}
        {hasActiveEpisode && selectedEpisode && (
          <EpisodeWorkspace
            selectedEpisode={selectedEpisode}
            selectedEpisodeId={selectedEpisodeId}
            clips={clips}
            selectedClip={selectedClip}
            groupedOutputs={groupedOutputs}
            approvedCount={approvedCount}
            rejectedCount={rejectedCount}
            showOutputReview={showOutputReview}
            episodeTitle={episodeTitleForm}
            setEpisodeTitle={setEpisodeTitleForm}
            contextForm={contextForm}
            setContextForm={setContextForm}
            transcriptText={transcriptText}
            setTranscriptText={setTranscriptText}
            transcriptFile={transcriptFile}
            setTranscriptFile={setTranscriptFile}
            audioAssetFile={audioAssetFile}
            setAudioAssetFile={setAudioAssetFile}
            videoAssetFile={videoAssetFile}
            setVideoAssetFile={setVideoAssetFile}
            documentFiles={documentFiles}
            setDocumentFiles={setDocumentFiles}
            documentInputKey={documentInputKey}
            renderTypes={renderTypes}
            renderError={renderError}
            sectionFilter={sectionFilter}
            setSectionFilter={setSectionFilter}
            statusFilter={statusFilter}
            setStatusFilter={setStatusFilter}
            analysis={analysis}
            setAnalysis={setAnalysis}
            busy={busy}
            canAnalyze={canAnalyze}
            hasAnyContent={hasAnyContent}
            isTranscribing={isTranscribing}
            canUploadTranscript={canUploadTranscript}
            canUploadDocuments={canUploadDocuments}
            hasMediaAsset={hasMediaAsset}
            visibleAnalysisEvent={visibleAnalysisEvent}
            sectionEvents={sectionEvents}
            transcriptionEvent={transcriptionEvent}
            transcriptionAssetType={transcriptionAssetType}

            keywordSuggestions={keywordSuggestions}
            keywordError={keywordError}
            openEpisodeDetails={openEpisodeDetails}
            exportEpisode={exportEpisode}
            saveContext={saveContext}
            uploadAsset={uploadAsset}
            uploadDocuments={uploadDocuments}
            uploadTranscript={uploadTranscript}
            autoUploadAsset={autoUploadAsset}
            autoUploadDocuments={autoUploadDocuments}
            autoUploadTranscript={autoUploadTranscript}
            audioUploadState={audioUploadState}
            videoUploadState={videoUploadState}
            docsUploadState={docsUploadState}
            transcriptUploadState={transcriptUploadState}
            setAudioUploadState={setAudioUploadState}
            setVideoUploadState={setVideoUploadState}
            setDocsUploadState={setDocsUploadState}
            setTranscriptUploadState={setTranscriptUploadState}
            setDocumentInputKey={setDocumentInputKey}
            existingAssets={existingAssets}
            deleteAsset={deleteAssetById}
            updateSectionEnabled={updateSectionEnabled}
            updateSectionCount={updateSectionCount}
            updateSectionDuration={updateSectionDuration}
            updateRenderType={updateRenderType}
            analyzeEpisode={analyzeEpisode}
            setSelectedClipId={(clipId) => setSelectedClipId(clipId)}
            setClipStatus={setClipStatus}
            suggestKeywords={suggestKeywords}
            deleteOutput={deleteOutput}
            renderClip={renderClip}
          />
        )}
      </section>
    </main>
    {episodeDeleteTarget && (
      <div className="modal-backdrop" role="presentation">
        <section className="settings-dialog delete-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-episode-title">
          <div className="settings-head">
            <div>
              <span className="eyebrow">
                <Trash2 size={14} />
                Episode History
              </span>
              <h2 id="delete-episode-title">Delete episode?</h2>
            </div>
            <button
              className="ghost icon-button"
              type="button"
              onClick={() => setEpisodeDeleteTarget(null)}
              disabled={busy === "Delete episode"}
              aria-label="Close delete confirmation"
            >
              <XCircle size={18} />
            </button>
          </div>

          <div className="delete-dialog-body">
            <strong>{episodeDeleteTarget.title}</strong>
            <small>Outputs, transcripts, assets, and exports will be removed.</small>
            {episodeDeleteError && (
              <div className="status-line error" role="alert">{episodeDeleteError}</div>
            )}
          </div>

          <div className="settings-actions">
            <button
              className="ghost"
              type="button"
              onClick={() => setEpisodeDeleteTarget(null)}
              disabled={busy === "Delete episode"}
            >
              Cancel
            </button>
            <button
              className="danger"
              type="button"
              onClick={confirmDeleteEpisode}
              disabled={busy === "Delete episode"}
            >
              <Trash2 size={16} />
              {busy === "Delete episode" ? "Deleting" : "Delete"}
            </button>
          </div>
        </section>
      </div>
    )}
    {clipDeleteTarget && (
      <div className="modal-backdrop" role="presentation">
        <section className="settings-dialog delete-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-clip-title">
          <div className="settings-head">
            <div>
              <span className="eyebrow">
                <Trash2 size={14} />
                Clip
              </span>
              <h2 id="delete-clip-title">Delete clip?</h2>
            </div>
            <button
              className="ghost icon-button"
              type="button"
              onClick={() => setClipDeleteTarget(null)}
              disabled={busy === "Delete output"}
              aria-label="Close delete confirmation"
            >
              <XCircle size={18} />
            </button>
          </div>

          <div className="delete-dialog-body">
            <strong>{clipLabel(clipDeleteTarget)}</strong>
            <small>The clip and all its rendered outputs will be removed.</small>
            {clipDeleteError && (
              <div className="status-line error" role="alert">{clipDeleteError}</div>
            )}
          </div>

          <div className="settings-actions">
            <button
              className="ghost"
              type="button"
              onClick={() => setClipDeleteTarget(null)}
              disabled={busy === "Delete output"}
            >
              Cancel
            </button>
            <button
              className="danger"
              type="button"
              onClick={confirmDeleteOutput}
              disabled={busy === "Delete output"}
            >
              <Trash2 size={16} />
              {busy === "Delete output" ? "Deleting" : "Delete"}
            </button>
          </div>
        </section>
      </div>
    )}
    {episodeDetailsOpen && selectedEpisode && (
      <div className="modal-backdrop" role="presentation">
        <section className="settings-dialog episode-dialog" role="dialog" aria-modal="true" aria-labelledby="episode-details-title">
          <div className="settings-head">
            <div>
              <span className="eyebrow">
                <FileText size={14} />
                Episode Workspace
              </span>
              <h2 id="episode-details-title">Episode details</h2>
            </div>
            <button
              className="ghost icon-button"
              type="button"
              onClick={() => setEpisodeDetailsOpen(false)}
              aria-label="Close episode details"
            >
              <XCircle size={18} />
            </button>
          </div>

          <form className="settings-form" onSubmit={saveEpisodeDetails}>
            <div className="settings-section">
              <div className="section-kicker">
                <FileText size={15} />
                Title
              </div>
              <label>
                Episode title
                <input
                  maxLength={255}
                  value={episodeDetailsForm.title}
                  onChange={(event) => setEpisodeDetailsForm({ ...episodeDetailsForm, title: event.target.value })}
                  placeholder="Untitled episode"
                />
              </label>
              <button
                className="secondary"
                type="button"
                onClick={autoTitleEpisode}
                disabled={episodeDetailsBusy || !selectedEpisodeId}
              >
                <Sparkles size={16} />
                {episodeDetailsBusy ? "Working" : "Auto title"}
              </button>
            </div>

            <div className="settings-section">
              <div className="section-kicker">
                <Clock3 size={15} />
                Recording
              </div>
              <label>
                Recording date
                <input
                  value={episodeDetailsForm.recording_date}
                  onChange={(event) => setEpisodeDetailsForm({ ...episodeDetailsForm, recording_date: event.target.value })}
                  placeholder="YYYY-MM-DD"
                />
              </label>
            </div>

            {episodeDetailsMessage && (
              <div className={`status-line ${episodeDetailsTone}`} role="alert">
                {episodeDetailsMessage}
              </div>
            )}

            <div className="settings-actions">
              <button className="ghost" type="button" onClick={() => setEpisodeDetailsOpen(false)}>
                Cancel
              </button>
              <button type="submit" disabled={episodeDetailsBusy}>
                <Save size={16} />
                {episodeDetailsBusy ? "Saving" : "Save details"}
              </button>
            </div>
          </form>
        </section>
      </div>
    )}
    {settingsOpen && (
      <div className="modal-backdrop" role="presentation">
        <section className="settings-dialog" role="dialog" aria-modal="true" aria-labelledby="settings-title">
          <div className="settings-head">
            <div>
              <span className="eyebrow">
                <Settings size={14} />
                User Settings
              </span>
              <h2 id="settings-title">Account</h2>
            </div>
            <button className="ghost icon-button" type="button" onClick={() => dismissSettings()} aria-label="Close settings">
              <XCircle size={18} />
            </button>
          </div>

          <form className="settings-form show-profile-form" onSubmit={saveShowProfile}>
            <div className="settings-section">
              <div className="section-kicker">
                <Radio size={15} />
                Show Profile
              </div>
              <p className="setup-hint" style={{ marginTop: 0, marginBottom: "0.75rem" }}>
                Used by the PRISM Agent across every episode — brand voice, mission, and audience context for clip selection and captions.
              </p>
              <div className="two-col">
                <label>
                  Show name
                  <input
                    value={showProfile.show_name ?? ""}
                    onChange={(e) => setShowProfile({ ...showProfile, show_name: e.target.value })}
                    placeholder="e.g. BetterTech"
                  />
                </label>
                <label>
                  Show tagline
                  <input
                    value={showProfile.show_tagline ?? ""}
                    onChange={(e) => setShowProfile({ ...showProfile, show_tagline: e.target.value })}
                    placeholder="e.g. Real conversations with engineering leaders"
                  />
                </label>
              </div>
              <label>
                Show mission
                <textarea
                  rows={2}
                  value={showProfile.show_mission ?? ""}
                  onChange={(e) => setShowProfile({ ...showProfile, show_mission: e.target.value })}
                  placeholder="e.g. Help B2B tech leaders make better decisions through honest, experience-driven insights"
                />
              </label>
              <label>
                Persistent audience (ICP) <span className="setup-label-hint">— overridden per episode when set</span>
                <textarea
                  rows={2}
                  value={showProfile.persistent_icp ?? ""}
                  onChange={(e) => setShowProfile({ ...showProfile, persistent_icp: e.target.value })}
                  placeholder="e.g. CTOs and VPs of Engineering at B2B SaaS companies, 50-500 employees"
                />
              </label>
              <label>
                Brand voice / tone
                <textarea
                  rows={2}
                  value={showProfile.brand_voice ?? ""}
                  onChange={(e) => setShowProfile({ ...showProfile, brand_voice: e.target.value })}
                  placeholder="e.g. Direct, no-hype, technically credible. Avoid buzzwords like 'synergy'."
                />
              </label>
              <label>
                Content goals
                <textarea
                  rows={2}
                  value={showProfile.content_goals ?? ""}
                  onChange={(e) => setShowProfile({ ...showProfile, content_goals: e.target.value })}
                  placeholder="e.g. Drive newsletter signups, position the host as a trusted advisor"
                />
              </label>
              <label>
                Content to avoid
                <textarea
                  rows={2}
                  value={showProfile.content_avoid ?? ""}
                  onChange={(e) => setShowProfile({ ...showProfile, content_avoid: e.target.value })}
                  placeholder="e.g. Competitor name-drops, politically sensitive topics, unverified claims"
                />
              </label>
            </div>
            {showProfileMessage && (
              <div className={`status-line ${showProfileTone}`} role="alert">
                {showProfileMessage}
              </div>
            )}
            <div className="settings-actions">
              <button type="submit" disabled={showProfileBusy}>
                <Save size={16} />
                {showProfileBusy ? "Saving" : "Save show profile"}
              </button>
            </div>
          </form>

          <form className="settings-form" onSubmit={saveSettings}>
            <div className="settings-section">
              <div className="section-kicker">
                <UserRound size={15} />
                Profile
              </div>
              <div className="two-col">
                <label>
                  Display name
                  <input
                    value={settingsForm.display_name}
                    onChange={(event) => setSettingsForm({ ...settingsForm, display_name: event.target.value })}
                  />
                </label>
                <label>
                  Username
                  <input
                    minLength={3}
                    value={settingsForm.username}
                    onChange={(event) => setSettingsForm({ ...settingsForm, username: event.target.value })}
                  />
                </label>
              </div>
            </div>

            <div className="settings-section">
              <div className="section-kicker">
                <KeyRound size={15} />
                Password
              </div>
              <label>
                Current password
                <input
                  autoComplete="current-password"
                  type="password"
                  value={settingsForm.currentPassword}
                  onChange={(event) => setSettingsForm({ ...settingsForm, currentPassword: event.target.value })}
                />
              </label>
              <div className="two-col">
                <label>
                  New password
                  <input
                    autoComplete="new-password"
                    minLength={MIN_SIGNUP_PASSWORD_LENGTH}
                    type="password"
                    value={settingsForm.newPassword}
                    onChange={(event) => setSettingsForm({ ...settingsForm, newPassword: event.target.value })}
                  />
                </label>
                <label>
                  Confirm new password
                  <input
                    autoComplete="new-password"
                    minLength={MIN_SIGNUP_PASSWORD_LENGTH}
                    type="password"
                    value={settingsForm.confirmPassword}
                    onChange={(event) => setSettingsForm({ ...settingsForm, confirmPassword: event.target.value })}
                  />
                </label>
              </div>
            </div>

            {settingsMessage && (
              <div className={`status-line ${settingsTone}`} role="alert">
                {settingsMessage}
              </div>
            )}

            <div className="settings-actions">
              <button className="ghost" type="button" onClick={() => dismissSettings()}>
                Cancel
              </button>
              <button type="submit" disabled={settingsBusy || !settingsForm.username.trim()}>
                <Save size={16} />
                {settingsBusy ? "Saving" : "Save settings"}
              </button>
            </div>
          </form>
        </section>
      </div>
    )}
    </>
  );
}

function isBeforeIsoTime(value: string, reference: string) {
  const time = Date.parse(value);
  const referenceTime = Date.parse(reference);
  return Number.isFinite(time) && Number.isFinite(referenceTime) && time < referenceTime;
}

function readStoredAuthSession() {
  try {
    const stored = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!stored) return null;
    const parsed = JSON.parse(stored) as AuthSession;
    return parsed?.access_token && parsed?.user ? parsed : null;
  } catch {
    return null;
  }
}

function storeAuthSession(session: AuthSession) {
  try {
    window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(session));
  } catch {
    // Browser storage may be unavailable in private or restricted sessions.
  }
}

function clearStoredAuthSession() {
  try {
    window.localStorage.removeItem(AUTH_STORAGE_KEY);
  } catch {
    // Browser storage may be unavailable in private or restricted sessions.
  }
}

function initialAuthMode(): "login" | "signup" {
  return window.location.pathname === SIGNUP_PATH ? "signup" : "login";
}

function isAuthPath() {
  return window.location.pathname === LOGIN_PATH || window.location.pathname === SIGNUP_PATH;
}

function replaceBrowserPath(path: string) {
  if (window.location.pathname === path) return;
  window.history.replaceState(null, "", path);
}
