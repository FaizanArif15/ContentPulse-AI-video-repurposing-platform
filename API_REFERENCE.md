# AURORA PRISM API Reference

Backend base URL for Docker:

```text
http://localhost:8100/api
```

Interactive OpenAPI docs:

```text
http://localhost:8100/docs
```

Database schema and table details are documented in [DATABASE_TABLES.md](DATABASE_TABLES.md). A visual ERD is available in [DATABASE_ERD.html](DATABASE_ERD.html).

Authentication is enabled by default. Call `POST /auth/login` and send the returned bearer token as:

```text
Authorization: Bearer <access_token>
```

For browser download URLs that cannot attach custom headers, the frontend appends `?token=<access_token>`.

The app supports database-backed sign up and login. If the `users` table is empty, these configured local credentials can bootstrap the first user:

```text
Username: admin
Password: aurora-admin
```

All endpoints return JSON unless the endpoint name says `download` or `stream`.

Streaming and download URLs can also accept `?token=<access_token>` because browsers cannot attach custom authorization headers to every media element or file navigation request.

## Authentication

### POST `/auth/signup`

Creates a database-backed user and returns a bearer session.

Input JSON:

```json
{
  "username": "operator",
  "display_name": "AURORA Operator",
  "password": "strong-password"
}
```

Output:

```json
{
  "access_token": "signed-session-token",
  "token_type": "bearer",
  "expires_at": 1790000000,
  "user": {
    "id": "user-uuid",
    "username": "operator",
    "display_name": "AURORA Operator"
  }
}
```

### POST `/auth/login`

Input JSON:

```json
{
  "username": "admin",
  "password": "aurora-admin"
}
```

Output:

```json
{
  "access_token": "signed-session-token",
  "token_type": "bearer",
  "expires_at": 1790000000,
  "user": {
    "id": "user-uuid",
    "username": "admin",
    "display_name": "AURORA Operator"
  }
}
```

### GET `/auth/me`

Returns the current authenticated user.

### PATCH `/auth/me`

Updates the current user's profile and optionally changes password. Returns a fresh bearer session.

Input JSON:

```json
{
  "username": "operator",
  "display_name": "AURORA Operator",
  "current_password": "old-password",
  "new_password": "new-password"
}
```

For profile-only changes, omit `current_password` and `new_password`. Password changes require the current password.

Output:

```json
{
  "access_token": "new-signed-session-token",
  "token_type": "bearer",
  "expires_at": 1790000000,
  "user": {
    "id": "user-uuid",
    "username": "operator",
    "display_name": "AURORA Operator"
  }
}
```

### POST `/auth/logout`

Returns `{ "status": "ok" }`. The backend revokes the current token for the running process and the browser clears its stored session token.

## Common Values

Clip statuses:

```json
["draft", "recommended", "approved", "rejected", "exported"]
```

Output section keys:

```json
["tiktok", "instagram_reels", "youtube_shorts", "linkedin", "highlights"]
```

Render types:

```json
["video", "audio"]
```

AI providers:

```json
["azure_openai", "openai"]
```

Provider is always resolved from `.env` — the `ai_provider` field in the request body is ignored by the backend. Resolution order:
1. `AI_PROVIDER` in `.env` if set and that provider is configured
2. OpenAI if `OPENAI_API_KEY` is present
3. Azure OpenAI if endpoint + key + deployment are set
4. Config default (`azure_openai`)

## Response Models

### EpisodeRead

```json
{
  "id": "uuid",
  "title": "Episode title",
  "recording_date": "2024-11-25",
  "status": "draft",
  "media_analysis_status": "none",
  "context": {
    "guest_name": "Dr. Seth Dobrin",
    "guest_role": "Founder and CEO",
    "guest_company": "Qantm AI",
    "icp": "B2B technology leaders",
    "hot_topic": "AI governance",
    "episode_plan": "Find strong shorts and deeper highlights"
  },
  "clip_count": 0,
  "asset_count": 0,
  "media_asset_count": 0,
  "transcript_segment_count": 0
}
```

### AssetRead

```json
{
  "id": "uuid",
  "asset_type": "video",
  "filename": "episode.mp4",
  "content_type": "video/mp4",
  "has_extracted_text": false
}
```

### ClipRead

```json
{
  "id": "uuid",
  "episode_id": "uuid",
  "target_platform": "youtube_shorts",
  "status": "recommended",
  "start_seconds": 246.0,
  "end_seconds": 318.0,
  "duration_seconds": 72.0,
  "excerpt": "Transcript excerpt...",
  "reasoning": "Why this clip matters...",
  "metadata": [
    {
      "title": "A sharp BetterTech insight on AI strategy",
      "caption": "Caption text...",
      "hashtags": ["#BetterTech", "#AI"]
    }
  ],
  "rendered_clips": [
    {
      "id": "uuid",
      "render_type": "video",
      "status": "completed",
      "filename": "01-short-video-246.mp4",
      "error": null
    }
  ]
}
```

## System And Observability

### GET `/health`

Checks whether the backend is running.

Input: none

Output:

```json
{
  "status": "ok"
}
```

Example:

```bash
curl http://localhost:8100/api/health
```

### GET `/ai/providers`

Returns configured AI provider status.

Input: none

Output:

```json
{
  "default_provider": "azure_openai",
  "providers": ["azure_openai", "openai"],
  "azure_openai_configured": true,
  "azure_openai_transcription_configured": false,
  "openai_configured": false
}
```

### GET `/observability/langfuse`

Returns Langfuse observability status.

Input: none

Output:

```json
{
  "enabled": true,
  "configured": true,
  "sdk_available": true,
  "base_url": "http://langfuse-web:3000",
  "environment": "local",
  "release": "aurora-prism-mvp",
  "capture_llm_io": true,
  "max_llm_io_chars": 250000
}
```

LLM-backed analysis creates Langfuse generations named `llm_section_analysis`. When `capture_llm_io` is true, generation input includes the exact system/user messages and prompt payload, and output includes the raw assistant JSON, token usage, retry metadata, provider, model, and prompt version.

## Episodes

### GET `/episodes`

Lists the authenticated user's episodes, newest first. Other users' episode history is hidden.

Input: none

Output:

```json
[
  {
    "id": "uuid",
    "title": "Episode title",
    "recording_date": "2024-11-25",
    "status": "analyzed",
    "media_analysis_status": "completed",
    "context": {
      "guest_name": "Guest name",
      "guest_role": "Guest role",
      "guest_company": "Guest company",
      "icp": "B2B tech leaders",
      "hot_topic": "AI strategy",
      "episode_plan": "Find strong shorts"
    },
    "clip_count": 10,
    "asset_count": 4,
    "media_asset_count": 2,
    "transcript_segment_count": 603
  }
]
```

### POST `/episodes`

Creates a new episode owned by the authenticated user. Status defaults to `draft`. If no title is supplied, the API uses `Untitled episode` so the UI can create a workspace first and name it later.

Input JSON:

```json
{
  "title": "Dr. Seth Dobrin - Preventing Global Tech Homogenization",
  "recording_date": "2024-11-25"
}
```

Required fields: none

Output: `EpisodeRead`

Example:

```bash
curl -X POST http://localhost:8100/api/episodes \
  -H "Content-Type: application/json" \
  -d '{"title":"Demo Episode"}'
```

### GET `/episodes/{episode_id}`

Fetches one episode by ID.

Path params:

- `episode_id`: episode UUID

Output: `EpisodeRead`

Errors:

- `404` if the episode does not exist

### PATCH `/episodes/{episode_id}`

Updates editable episode details. This is used by the episode details dialog for the episode title and recording date.

Path params:

- `episode_id`: episode UUID

Input JSON:

```json
{
  "title": "Enterprise AI Governance with Dr. Seth Dobrin",
  "recording_date": "2024-11-25"
}
```

All fields are optional. A blank recording date is stored as `null`; a blank title becomes `Untitled episode`.

Output: `EpisodeRead`

Errors:

- `404` if the episode does not exist or does not belong to the authenticated user

### POST `/episodes/{episode_id}/auto-title`

Generates and saves a concise episode title (up to 50 words) from episode metadata, context, and a short transcript excerpt. No supporting documents are sent to the LLM. The frontend uses this endpoint from Episode details and automatically after analysis when the episode is still named `Untitled episode`. If the LLM provider is unavailable, the API falls back to a local title heuristic.

Path params:

- `episode_id`: episode UUID

Input JSON:

```json
{
  "ai_provider": "azure_openai"
}
```

Output: `EpisodeRead`

Errors:

- `404` if the episode does not exist or does not belong to the authenticated user

### DELETE `/episodes/{episode_id}`

Deletes one owned episode from history. Child records such as context, assets, transcript segments, clips, rendered clips, and export packs are removed through episode cascades.

Path params:

- `episode_id`: episode UUID

Output:

```json
{
  "status": "deleted",
  "episode_id": "uuid"
}
```

Errors:

- `404` if the episode does not exist or does not belong to the authenticated user

### PATCH `/episodes/{episode_id}/context`

Creates or updates Intake context for an episode.

Path params:

- `episode_id`: episode UUID

Input JSON:

```json
{
  "guest_name": "Dr. Seth Dobrin",
  "guest_role": "Founder and CEO",
  "guest_company": "Qantm AI",
  "icp": "B2B technology leaders and enterprise product teams",
  "hot_topic": "AI governance and business impact",
  "episode_plan": "Find strong shorts and deeper highlights"
}
```

All fields are optional, but useful analysis requires business context.

Output:

```json
{
  "status": "saved",
  "episode_id": "uuid"
}
```

Errors:

- `404` if the episode does not exist

## Assets And Transcript

### POST `/episodes/{episode_id}/assets`

Uploads a media file, document, image, or brand reference. When `asset_type=audio` and the file is a supported audio format, WhisperX transcription starts automatically as a background task after the upload returns. Progress and errors are streamed via the analysis-events SSE endpoint using `transcription.*` event types. If WhisperX is not installed, a `transcription.error` event is emitted with the reason.

Background WhisperX output is stored in `whisperx_segments` and `transcript_words`. Pasted or uploaded text transcripts use the separate `transcript_segments` table.

Content type:

```text
multipart/form-data
```

Form fields:

- `file`: uploaded file, required
- `asset_type`: string, required

Recommended `asset_type` values:

```json
["video", "audio", "guest_document", "guest_headshot", "brand_reference"]
```

Supported examples:

- Video: MP4/MOV
- Audio: WAV/MP3/M4A
- Transcript/supporting docs: TXT/PDF/DOCX/CSV/VTT/SRT
- Images: PNG/JPG/WebP

PDF, DOCX, TXT, Markdown, CSV, VTT, and SRT uploads are parsed into `assets.extracted_text`.
Parsed `guest_document`, `brand_reference`, `document`, and `supporting_document` assets are included as supporting context during analysis.

Output: `AssetRead`

Transcription SSE event types (streamed to `GET /episodes/{id}/analysis-events`):

| Event type | Meaning |
| --- | --- |
| `transcription.started` | WhisperX has begun processing |
| `transcription.processing` | Transcription complete, saving segments to DB |
| `transcription.completed` | Segments and words saved; `data` includes `segment_count` and `word_count` |
| `transcription.error` | Transcription failed; `message` has the reason |

Example:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/assets \
  -F "asset_type=audio" \
  -F "file=@episode.wav"
```

Errors:

- `404` if the episode does not exist

### POST `/episodes/{episode_id}/transcript`

Uploads or pastes a transcript source. Existing parsed transcript segments for the episode are replaced after parsing. Use `POST /assets` with `asset_type=audio` for the normal app audio flow — that triggers background WhisperX transcription automatically.

Content type:

```text
multipart/form-data
```

Option A input fields:

- `file`: transcript document file (`.txt`, `.md`, `.vtt`, `.srt`, `.csv`, `.pdf`, `.docx`)
- `source_format`: optional, one of `txt`, `md`, `vtt`, `srt`, `csv`, `pdf`, `docx`

Supported transcript document files:

- `txt`, `md`, `vtt`, `srt`, `csv`, `pdf`, `docx`
- PDF/DOCX transcript files are stored as `transcript_source` assets and parsed into transcript segments

Transcribable audio/video files submitted to this endpoint are accepted and transcribed synchronously, but the UI uses the background `/assets` upload path for audio.

Option B input fields:

- `content`: pasted transcript text
- `source_format`: optional, default `txt`

Output:

```json
{
  "segment_count": 603,
  "first_timestamp": 2.053,
  "last_timestamp": 3588.2
}
```

Example with file:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/transcript \
  -F "source_format=txt" \
  -F "file=@seth-dobrin-bt-podcast.txt"
```

Example with pasted content:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/transcript \
  -F "source_format=txt" \
  -F "content=Speaker (00:01.000)
This is the transcript text."
```

Errors:

- `400` if neither `file` nor `content` is provided
- `400` if parsing produces no segments
- `404` if the episode does not exist

### GET `/episodes/{episode_id}/transcripts`

Returns parsed `transcript_segments` rows for an episode. These are created by pasted or uploaded transcript sources, and by the synchronous audio path on `POST /transcript`. Background `asset_type=audio` WhisperX uploads are stored in `whisperx_segments` for analysis and word-timestamp lookup.

Output:

```json
{
  "podcast_id": "episode-uuid",
  "segments": [
    {
      "id": "segment-uuid",
      "speaker": null,
      "start": 125.42,
      "end": 129.81,
      "text": "World models are fundamentally different."
    },
    {
      "id": "segment-uuid",
      "speaker": null,
      "start": 129.82,
      "end": 132.55,
      "text": "Can you explain why?"
    }
  ]
}
```

`speaker` is `null` for text transcript sources. WhisperX diarization (when `WHISPERX_DIARIZE=true`) stores the assigned label (e.g. `SPEAKER_00`) in this field — it is not embedded in the segment text.

Errors:

- `404` if the episode does not exist

### GET `/episodes/{episode_id}/transcripts/words`

Returns WhisperX word-level timestamps grouped by `whisperx_segments` row. Returns an empty array for text transcript uploads or WhisperX runs that did not produce aligned words.

Output:

```json
[
  {
    "segment_id": "segment-uuid",
    "words": [
      { "word": "World", "start": 125.42, "end": 125.71 },
      { "word": "models", "start": 125.72, "end": 126.03 }
    ]
  }
]
```

Segments with no word-level data are omitted from the response.

In this response, `segment_id` is the parent `whisperx_segments.id`.

Errors:

- `404` if the episode does not exist

## Analysis

### POST `/episodes/{episode_id}/analyze`

Runs section-specific output analysis for an episode. A transcript must already exist.

Path params:

- `episode_id`: episode UUID

Input JSON:

```json
{
  "ai_provider": "azure_openai",
  "custom_instructions": "Focus on AI governance and avoid salesy outputs.",
  "sections": {
    "tiktok": { "enabled": true, "target_count": 3, "duration_min_seconds": 30, "duration_max_seconds": 60 },
    "instagram_reels": { "enabled": true, "target_count": 3, "duration_min_seconds": 30, "duration_max_seconds": 75 },
    "youtube_shorts": { "enabled": true, "target_count": 3, "duration_min_seconds": 30, "duration_max_seconds": 90 },
    "linkedin": { "enabled": true, "target_count": 3, "duration_min_seconds": 45, "duration_max_seconds": 120 },
    "highlights": { "enabled": false, "target_count": 3, "duration_min_seconds": 180, "duration_max_seconds": 360 }
  }
}
```

Field notes:

- `ai_provider`: informational field sent by the frontend — **the backend ignores it and always resolves the provider from `.env`** (see provider selection priority above)
- `sections`: enabled output sections, per-section target counts, and optional per-section duration ranges
- `sections.*.duration_min_seconds` and `sections.*.duration_max_seconds`: custom timing for that section, in seconds
- `target_count`: 1 to 10 per section; defaults to 3
- Provider-backed section specialists select clips directly from transcript, context, and supporting documents. Provider errors or unusable LLM output fail the analysis.

Default durations:

- TikTok: 30-60 seconds
- Reels: 30-75 seconds
- YouTube Shorts: 30-90 seconds
- LinkedIn: 45-120 seconds
- Highlights: 180-360 seconds

Output:

```json
{
  "episode_id": "episode-uuid",
  "status": "completed",
  "summary": "Generated 12 section outputs across tiktok, instagram_reels, youtube_shorts, linkedin using langgraph_azure_openai(...).",
  "generated_clip_count": 12
}
```

Errors:

- `400` if transcript input is missing, an enabled section cannot produce usable LLM output, or provider configuration fails
- `404` if the episode does not exist or does not belong to the authenticated user

### GET `/episodes/{episode_id}/analysis-events`

Streams Server-Sent Events for analysis progress and background WhisperX transcription progress.

Query params:

- `since`: optional event id cursor. When supplied, the stream starts after that id.

Event payload shape:

```json
{
  "id": 42,
  "episode_id": "episode-uuid",
  "event_type": "analysis.completed",
  "message": "Analysis completed with 12 outputs",
  "level": "success",
  "progress": 100,
  "data": { "generated_clip_count": 12 },
  "created_at": "2026-06-04T10:22:00Z"
}
```

Common event prefixes:

- `analysis.*`: analysis request, input loading, section specialists, saving, completion, or failure
- `transcription.*`: background WhisperX start, processing, completion, or failure

Errors:

- `404` if the episode does not exist or does not belong to the authenticated user

## Clips

### GET `/episodes/{episode_id}/clips`

Lists section outputs for an episode.

Path params:

- `episode_id`: episode UUID

Query params:

- `target_platform`: optional section key such as `tiktok`, `instagram_reels`, `youtube_shorts`, `linkedin`, or `highlights`
- `status`: optional output status

Output:

```json
[
  {
    "id": "clip-uuid",
    "episode_id": "episode-uuid",
    "target_platform": "tiktok",
    "status": "recommended",
    "start_seconds": 246.0,
    "end_seconds": 318.0,
    "duration_seconds": 72.0,
    "excerpt": "Transcript excerpt...",
    "reasoning": "Why this clip matters...",
    "metadata": [],
    "rendered_clips": []
  }
]
```

Example:

```bash
curl "http://localhost:8100/api/episodes/{episode_id}/clips?target_platform=tiktok&status=recommended"
```

### GET `/clips/{clip_id}`

Fetches one clip recommendation with metadata and rendered outputs.

Path params:

- `clip_id`: clip UUID

Output: `ClipRead`

Errors:

- `404` if the clip does not exist

### POST `/clips/{clip_id}/keyword-suggestions`

Suggests related SEO keywords, YouTube tags, and visible hashtags for one output. When `YOUTUBE_API_KEY` is not configured, the endpoint returns deterministic mock suggestions with the same response shape.

Input JSON:

```json
{
  "max_keywords": 12,
  "max_videos": 8
}
```

Optional input:

```json
{
  "query": "enterprise AI governance",
  "max_keywords": 12,
  "max_videos": 8
}
```

Output:

```json
{
  "clip_id": "uuid",
  "query": "enterprise AI governance",
  "source": "mock",
  "region_code": "US",
  "relevance_language": "en",
  "seo_keywords": [
    {
      "term": "enterprise ai",
      "score": 1.0,
      "sources": ["mock", "clip_context"],
      "reason": "mocked from clip, metadata, and episode context for UI review"
    }
  ],
  "youtube_tags": ["enterprise ai"],
  "hashtags": ["#EnterpriseAI"],
  "related_video_count": 3,
  "related_video_titles": ["Mock: Enterprise AI Strategy Lessons"],
  "warning": "YOUTUBE_API_KEY is not configured; showing mock keyword suggestions."
}
```

Errors:

- `404` if the clip does not exist or does not belong to the authenticated user

### PATCH `/clips/{clip_id}/status`

Updates an output status, such as approved or rejected.

Path params:

- `clip_id`: clip UUID

Input JSON:

```json
{
  "status": "approved"
}
```

Output: `ClipRead`

Errors:

- `404` if the clip does not exist

### DELETE `/clips/{clip_id}`

Deletes one owned clip recommendation and its metadata/render records.

Path params:

- `clip_id`: clip UUID

Output:

```json
{
  "status": "deleted",
  "clip_id": "clip-uuid"
}
```

Errors:

- `404` if the clip does not exist

## Rendering

### POST `/clips/{clip_id}/render`

Renders draft media for a clip using FFmpeg.

Path params:

- `clip_id`: clip UUID

Input JSON:

```json
{
  "render_types": ["video", "audio"]
}
```

Behavior:

- `video` creates an MP4 clip from the uploaded source video.
- `audio` creates an audio-only file from the uploaded source audio or video.

Output:

```json
[
  {
    "id": "render-uuid",
    "render_type": "video",
    "status": "completed",
    "filename": "01-short-video-246.mp4",
    "error": null
  }
]
```

Errors:

- `400` if no compatible media asset exists or FFmpeg is unavailable
- `404` if the clip does not exist

### GET `/renders/{render_id}/download`

Downloads one rendered clip file.

Path params:

- `render_id`: rendered clip UUID

Output:

- File download response

Errors:

- `404` if the rendered clip or file does not exist

### GET `/renders/{render_id}/stream`

Streams one rendered clip for inline browser playback. The response uses `video/mp4` for video renders and `audio/mp4` for audio renders.

Path params:

- `render_id`: rendered clip UUID

Output:

- File response suitable for `<video>` or `<audio>` preview

Errors:

- `404` if the rendered clip or file does not exist

## Export Packs

### POST `/episodes/{episode_id}/exports`

Creates a ZIP handoff package for approved outputs. If no outputs are approved, the current implementation falls back to the top five outputs.

Path params:

- `episode_id`: episode UUID

Input: none

Output:

```json
{
  "id": "export-pack-uuid",
  "status": "completed",
  "filename": "Episode-title-handoff.zip",
  "error": null
}
```

Package contents:

- Approved or fallback media files
- `handoff.md`
- `handoff.pdf`
- `handoff.docx`
- `clips.csv`
- Metadata, transcript excerpts, reasoning, titles, captions, CTAs, and thumbnail concepts

Errors:

- `404` if the episode does not exist

### GET `/exports/{export_id}/download`

Downloads one export ZIP.

Path params:

- `export_id`: export pack UUID

Output:

- File download response

Errors:

- `404` if the export pack or ZIP file does not exist

## Typical End-To-End Flow

1. Create episode:

```bash
curl -X POST http://localhost:8100/api/episodes \
  -H "Content-Type: application/json" \
  -d '{"title":"Demo Episode"}'
```

2. Save context:

```bash
curl -X PATCH http://localhost:8100/api/episodes/{episode_id}/context \
  -H "Content-Type: application/json" \
  -d '{"guest_name":"Demo Guest","icp":"B2B tech leaders","hot_topic":"AI strategy"}'
```

3. Upload media asset:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/assets \
  -F "asset_type=video" \
  -F "file=@episode.mp4"
```

4. Upload transcript:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/transcript \
  -F "file=@transcript.txt"
```

5. Analyze:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/analyze \
  -H "Content-Type: application/json" \
  -d '{"ai_provider":"azure_openai","sections":{"tiktok":{"enabled":true,"target_count":3,"duration_min_seconds":30,"duration_max_seconds":60},"instagram_reels":{"enabled":true,"target_count":3,"duration_min_seconds":30,"duration_max_seconds":75},"youtube_shorts":{"enabled":true,"target_count":3,"duration_min_seconds":30,"duration_max_seconds":90},"linkedin":{"enabled":true,"target_count":3,"duration_min_seconds":45,"duration_max_seconds":120},"highlights":{"enabled":false,"target_count":3,"duration_min_seconds":180,"duration_max_seconds":360}}}'
```

6. Approve an output:

```bash
curl -X PATCH http://localhost:8100/api/clips/{clip_id}/status \
  -H "Content-Type: application/json" \
  -d '{"status":"approved"}'
```

7. Render output:

```bash
curl -X POST http://localhost:8100/api/clips/{clip_id}/render \
  -H "Content-Type: application/json" \
  -d '{"render_types":["video","audio"]}'
```

8. Create export:

```bash
curl -X POST http://localhost:8100/api/episodes/{episode_id}/exports
```

9. Download export:

```bash
curl -L http://localhost:8100/api/exports/{export_id}/download -o handoff.zip
```

## Error Format

FastAPI returns validation and API errors in this general format:

```json
{
  "detail": "Episode not found"
}
```

Validation errors may return an array under `detail` with field-specific messages.
