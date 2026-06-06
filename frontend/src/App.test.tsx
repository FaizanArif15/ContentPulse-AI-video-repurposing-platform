import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { AnalysisEvent, AuthSession } from "./types";

class MockEventSource {
  static instances: MockEventSource[] = [];
  onerror: (() => void) | null = null;
  private listeners = new Map<string, Array<(event: MessageEvent<string>) => void>>();

  constructor(public url: string) {
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: EventListener) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(listener as (event: MessageEvent<string>) => void);
    this.listeners.set(type, listeners);
  }

  close = vi.fn();

  emitAnalysis(event: AnalysisEvent) {
    const payload = new MessageEvent("analysis", { data: JSON.stringify(event) });
    this.listeners.get("analysis")?.forEach((listener) => listener(payload));
  }
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  MockEventSource.instances = [];
});

describe("App", () => {
  it("renders the login screen before authentication", async () => {
    render(<App />);
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("renders the dashboard shell for an authenticated session", async () => {
    storeTestSession();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/auth/me")) {
          return {
            ok: true,
            json: async () => testSession.user
          };
        }
        if (url.includes("/ai/providers")) {
          return jsonResponse(testAiProviderStatus);
        }
        return {
          ok: true,
          json: async () => []
        };
      })
    );
    render(<App />);
    expect(await screen.findByRole("heading", { name: "All Episode Stats" })).toBeInTheDocument();
    expect(screen.getByText("0 episodes")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Dashboard totals")).getByText("Total outputs")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Platform output totals")).getByText("TikTok")).toBeInTheDocument();
  });

  it("shows analysis SSE progress only after Run Analysis is clicked", async () => {
    storeTestSession();
    vi.stubGlobal("EventSource", MockEventSource);
    vi.stubGlobal("fetch", vi.fn(fetchForAnalyzableEpisode));

    render(<App />);

    expect(screen.queryByText("Running section specialists")).not.toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Analyzable Episode" }));
    fireEvent.click(await screen.findByLabelText("TikTok enabled"));
    fireEvent.click(await screen.findByRole("button", { name: "Run Analysis" }));

    expect(await screen.findByText("Starting analysis")).toBeInTheDocument();
    await waitFor(() => expect(MockEventSource.instances).toHaveLength(1));
    expect(MockEventSource.instances[0].url).toContain("/episodes/episode-1/analysis-events");

    act(() => {
      MockEventSource.instances[0].emitAnalysis({
        id: 2,
        episode_id: "episode-1",
        event_type: "analysis.section_specialists",
        message: "Running section specialists",
        level: "info",
        progress: 55,
        data: {},
        created_at: new Date().toISOString()
      });
    });

    expect(await screen.findByText("Running section specialists")).toBeInTheDocument();
    expect(screen.getByText("55%")).toBeInTheDocument();
  });

  it("refreshes episode content after transcription completion unlocks analysis", async () => {
    storeTestSession();
    vi.stubGlobal("EventSource", MockEventSource);

    let transcriptionCompleted = false;
    let episodeRequests = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/auth/me")) {
        return jsonResponse(testSession.user);
      }
      if (url.includes("/ai/providers")) {
        return jsonResponse(testAiProviderStatus);
      }
      if (url.includes("/episodes/episode-1/assets") && init?.method === "POST") {
        return jsonResponse({ id: "asset-1", status: "uploaded" });
      }
      if (url.includes("/clips")) {
        return jsonResponse([]);
      }
      if (url.includes("/episodes")) {
        episodeRequests += 1;
        return jsonResponse([
          {
            id: "episode-1",
            title: "Needs transcription",
            status: "draft",
            context: null,
            clip_count: 0,
            asset_count: transcriptionCompleted ? 1 : 0,
            media_asset_count: transcriptionCompleted ? 1 : 0,
            transcript_segment_count: 0,
            whisperx_segment_count: transcriptionCompleted ? 27 : 0
          }
        ]);
      }
      return jsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "Needs transcription" }));
    fireEvent.click(screen.getByLabelText("TikTok enabled"));

    expect(await screen.findByText(/Upload audio, video, or a transcript to continue/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run Analysis" })).toBeDisabled();

    const audioInput = container.querySelector('input[accept="audio/*"]');
    expect(audioInput).toBeInstanceOf(HTMLInputElement);
    const audioForm = audioInput?.closest("form");
    expect(audioForm).not.toBeNull();

    fireEvent.change(audioInput as HTMLInputElement, {
      target: {
        files: [new File(["test audio"], "episode.m4a", { type: "audio/mp4" })]
      }
    });
    fireEvent.click(within(audioForm as HTMLFormElement).getByRole("button", { name: /Upload & Transcribe/ }));

    await waitFor(() => expect(MockEventSource.instances).toHaveLength(1));
    await waitFor(() => expect(episodeRequests).toBeGreaterThanOrEqual(2));

    transcriptionCompleted = true;
    act(() => {
      MockEventSource.instances[0].emitAnalysis({
        id: 3,
        episode_id: "episode-1",
        event_type: "transcription.completed",
        message: "Transcription saved - 27 segments, 354 words",
        level: "success",
        progress: 100,
        data: {},
        created_at: new Date(Date.now() + 1000).toISOString()
      });
    });

    await waitFor(() => {
      expect(screen.queryByText(/Upload audio, video, or a transcript to continue/)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Run Analysis" })).toBeEnabled();
    });
    expect(MockEventSource.instances[0].close).toHaveBeenCalled();
  });

  it("disables run analysis when a selected section has a duration warning", async () => {
    storeTestSession();
    vi.stubGlobal("fetch", vi.fn(fetchForDurationWarningEpisode()));

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "Duration Warning Episode" }));
    fireEvent.click(await screen.findByLabelText("LinkedIn enabled"));

    expect(await screen.findByText(/WhisperX transcript is only 70s/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run Analysis" })).toBeDisabled();
  });

  it("disables re-run analysis when a selected section has a duration warning", async () => {
    storeTestSession();
    vi.stubGlobal("fetch", vi.fn(fetchForDurationWarningEpisode({ clipCount: 1 })));

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "Duration Warning Episode" }));
    fireEvent.click(await screen.findByLabelText("LinkedIn enabled"));

    expect(await screen.findByText(/WhisperX transcript is only 70s/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Re-run Analysis" })).toBeDisabled();
  });
});

const testSession: AuthSession = {
  access_token: "test-token",
  token_type: "bearer",
  expires_at: 9999999999,
  user: {
    id: "user-1",
    username: "operator",
    display_name: "Operator One"
  }
};

function storeTestSession() {
  window.localStorage.setItem("aurora-prism:auth-session", JSON.stringify(testSession));
}

async function fetchForAnalyzableEpisode(input: RequestInfo | URL, init?: RequestInit) {
  const url = String(input);
  if (url.includes("/auth/me")) {
    return jsonResponse(testSession.user);
  }
  if (url.includes("/ai/providers")) {
    return jsonResponse(testAiProviderStatus);
  }
  if (url.includes("/episodes/episode-1/analyze") && init?.method === "POST") {
    return jsonResponse({
      episode_id: "episode-1",
      status: "completed",
      summary: "Done",
      generated_clip_count: 0
    });
  }
  if (url.includes("/clips")) {
    return jsonResponse([]);
  }
  if (url.includes("/episodes")) {
    return jsonResponse([
      {
        id: "episode-1",
        title: "Analyzable Episode",
        status: "draft",
        context: {
          guest_name: "Demo Guest",
          guest_role: null,
          guest_company: null,
          icp: null,
          hot_topic: null,
          episode_plan: null
        },
        clip_count: 0,
        asset_count: 0,
        media_asset_count: 0,
        transcript_segment_count: 12
      }
    ]);
  }
  return jsonResponse({});
}

function fetchForDurationWarningEpisode({ clipCount = 0 } = {}) {
  return async function fetchDurationWarningEpisode(input: RequestInfo | URL) {
    const url = String(input);
    if (url.includes("/auth/me")) {
      return jsonResponse(testSession.user);
    }
    if (url.includes("/ai/providers")) {
      return jsonResponse(testAiProviderStatus);
    }
    if (url.includes("/clips")) {
      return jsonResponse(clipCount ? [durationWarningClip] : []);
    }
    if (url.includes("/episodes")) {
      return jsonResponse([
        {
          id: "episode-1",
          title: "Duration Warning Episode",
          status: "draft",
          media_analysis_status: "idle",
          context: null,
          clip_count: clipCount,
          asset_count: 1,
          media_asset_count: 1,
          transcript_segment_count: 0,
          whisperx_segment_count: 27,
          whisperx_duration_seconds: 70
        }
      ]);
    }
    return jsonResponse({});
  };
}

const durationWarningClip = {
  id: "clip-1",
  episode_id: "episode-1",
  target_platform: "linkedin",
  status: "recommended",
  start_seconds: 0,
  end_seconds: 70,
  duration_seconds: 70,
  segments: null,
  excerpt: "Short transcript excerpt",
  reasoning: "Useful LinkedIn moment",
  metadata: [
    {
      title: "LinkedIn clip",
      caption: "Caption text",
      hashtags: []
    }
  ],
  rendered_clips: []
};

const testAiProviderStatus = {
  default_provider: "openai",
  providers: ["azure_openai", "openai"],
  azure_openai_configured: false,
  azure_openai_transcription_configured: false,
  openai_configured: true
};

function jsonResponse(value: unknown) {
  return {
    ok: true,
    json: async () => value,
    text: async () => JSON.stringify(value),
    statusText: "OK"
  } as Response;
}
