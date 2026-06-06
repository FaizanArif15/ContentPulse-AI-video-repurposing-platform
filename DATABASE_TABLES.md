# AURORA PRISM Database Tables

This project uses PostgreSQL for the main application database.

This document is the maintained database reference for the application schema. The visual diagram is maintained in [DATABASE_ERD.html](DATABASE_ERD.html).

## Connection

Local `.env` connection string:

```text
DATABASE_URL=postgresql+asyncpg://aurora:aurora@localhost:55433/aurora_prism
```

pgAdmin connection fields:

| Field | Value |
| --- | --- |
| Host name/address | `localhost` |
| Port | `55433` |
| Maintenance database | `aurora_prism` |
| Username | `aurora` |
| Password | `aurora` |

Docker backend connection:

```text
postgresql+asyncpg://aurora:aurora@postgres:5432/aurora_prism
```

The app schema is defined in `backend/app/models/entities.py` and created by Alembic migrations in `backend/alembic/versions/`.

## Table Count

The main app database has 11 application tables.

| # | Table | Purpose |
| --- | --- | --- |
| 1 | `users` | Stores sign-up/login users and password hashes. |
| 2 | `episodes` | Stores podcast episode records and workflow status. |
| 3 | `episode_contexts` | Stores guest profile, ideal customer profile, hot topic, and episode plan for one episode. |
| 4 | `assets` | Stores uploaded media, documents, brand references, paths, and extracted text. |
| 5 | `transcript_segments` | Stores parsed pasted/uploaded transcript rows for an episode. |
| 6 | `whisperx_segments` | Stores WhisperX audio transcription segments separately from uploaded transcript text. |
| 7 | `transcript_words` | Stores word-level timestamps aligned by WhisperX, linked to their parent WhisperX segment. |
| 8 | `clip_candidates` | Stores section-specific output windows, timing, status, excerpt, and reasoning. |
| 9 | `clip_metadata` | Stores titles, captions, and hashtags for clips. Platform comes from `clip_candidates.target_platform`. |
| 10 | `rendered_clips` | Stores render output records, file paths, filenames, status, and errors. |
| 11 | `export_packs` | Stores export ZIP handoff package records. |

## Tables

### `users`

Application users for sign up and login.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `username` | `String(255)` | Unique normalized username. |
| `display_name` | `String(255)` | User-facing name. |
| `password_hash` | `Text` | PBKDF2-SHA256 password hash. |
| `is_active` | `Boolean` | Whether the user can sign in. |
| `last_login_at` | `DateTime(timezone=True)` | Last successful login timestamp. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Indexes:

- `ix_users_username` on `username`.

### `episodes`

Primary episode entity.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `owner_user_id` | `String(36)` | Optional foreign key to `users.id`; controls which logged-in user can see the episode and its history. |
| `title` | `String(255)` | Episode title. |
| `recording_date` | `String(64)` | Optional recording date. |
| `status` | `String(64)` | Episode workflow status, default `draft`. |
| `media_analysis_status` | `String(64)` | Status of FFmpeg silence detection analysis, default `none`. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationships:

- Belongs to one `users` row through `owner_user_id` when assigned.
- One episode has one `episode_contexts` row.
- One episode has many `assets`, `transcript_segments`, `whisperx_segments`, `clip_candidates`, and `export_packs`.

Indexes:

- `ix_episodes_owner_user_id` on `owner_user_id`.

### `episode_contexts`

Episode intake, guest profile, and strategy context.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Unique foreign key to `episodes.id`. |
| `guest_name` | `String(255)` | Optional guest name from Intake. |
| `guest_role` | `String(255)` | Optional guest role/title from Intake. |
| `guest_company` | `String(255)` | Optional guest company from Intake. |
| `icp` | `Text` | Ideal customer profile. |
| `hot_topic` | `Text` | Main hot topic. |
| `episode_plan` | `Text` | Optional editorial plan. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationship:

- Belongs to one `episodes` row.

### `assets`

Uploaded episode files.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Foreign key to `episodes.id`. |
| `asset_type` | `String(64)` | Example: `video`, `audio`, `guest_document`, `guest_headshot`, `brand_reference`. |
| `filename` | `String(512)` | Original or saved filename. |
| `content_type` | `String(255)` | MIME type when available. |
| `path` | `Text` | Storage path. |
| `extracted_text` | `Text` | Extracted document text when available. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Indexes:

- `ix_assets_episode_type` on `episode_id`, `asset_type`.

### `transcript_segments`

Parsed transcript content from pasted text, TXT/Markdown/CSV/VTT/SRT, PDF/DOCX transcript files, or the synchronous `/transcript` audio path. Analysis uses these rows as a fallback when no `whisperx_segments` rows exist.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Foreign key to `episodes.id`. |
| `start_seconds` | `Float` | Segment start time in seconds. |
| `end_seconds` | `Float` | Segment end time in seconds. |
| `text` | `Text` | Segment transcript text. |
| `speaker` | `String(255)` | Optional speaker label when supplied by the transcript source. Usually null for text uploads. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationship:

- Belongs to one `episodes` row.

Indexes:

- `ix_transcript_episode_start` on `episode_id`, `start_seconds`.

### `whisperx_segments`

Dedicated sentence-level segments produced by background WhisperX audio transcription. These are kept separate so uploaded transcript text and WhisperX output can coexist for the same episode. Analysis prefers `whisperx_segments` when present.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Foreign key to `episodes.id` (CASCADE DELETE). |
| `start_seconds` | `Float` | Segment start time in seconds. |
| `end_seconds` | `Float` | Segment end time in seconds. |
| `text` | `Text` | Segment transcript text. |
| `speaker` | `String(255)` | Optional speaker label from WhisperX diarization (e.g. `SPEAKER_00`, `SPEAKER_01`). `null` when diarization is disabled or the segment has no assigned speaker. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationships:

- Belongs to one `episodes` row.
- Has many `transcript_words` rows.

Indexes:

- `ix_whisperx_segments_episode_id` on `episode_id`.

### `transcript_words`

Word-level timestamps produced by WhisperX forced alignment (wav2vec2). Used for subtitle generation and precise cut-point alignment. Empty when no WhisperX-aligned words are available.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Foreign key to `episodes.id` (CASCADE DELETE). Indexed for episode-wide queries. |
| `whisperx_segment_id` | `String(36)` | Nullable foreign key to `whisperx_segments.id` (SET NULL). Links word to its parent WhisperX sentence. |
| `word` | `String(512)` | Individual word token. |
| `start_seconds` | `Float` | Word start time in seconds. |
| `end_seconds` | `Float` | Word end time in seconds. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationships:

- Belongs to one `episodes` row.
- Belongs to one `whisperx_segments` row through `whisperx_segment_id` when set.

Indexes:

- `ix_transcript_words_episode_id` on `episode_id`.

### `clip_candidates`

Generated section-specific output recommendations.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Foreign key to `episodes.id`. |
| `target_platform` | `String(64)` | Output section key such as `tiktok`, `instagram_reels`, `youtube_shorts`, `linkedin`, or `highlights`. |
| `status` | `String(64)` | Default `recommended`; can be approved, rejected, etc. |
| `start_seconds` | `Float` | Clip start time. |
| `end_seconds` | `Float` | Clip end time. |
| `excerpt` | `Text` | Transcript excerpt. |
| `reasoning` | `Text` | Why the clip was selected. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationships:

- Has many `clip_metadata` and `rendered_clips`.

Indexes:

- `ix_clips_episode_status` on `episode_id`, `status`.

### `clip_metadata`

Publishing metadata for clip candidates.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `clip_id` | `String(36)` | Foreign key to `clip_candidates.id`. |
| `title` | `String(255)` | Platform title. |
| `caption` | `Text` | Post caption. |
| `hashtags` | `JSON` | Hashtag list. |

Relationship:

- Belongs to one `clip_candidates` row.

### `rendered_clips`

Render job/output records.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `clip_id` | `String(36)` | Foreign key to `clip_candidates.id`. |
| `render_type` | `String(64)` | `video` or `audio`. |
| `status` | `String(64)` | Default `pending`; can become `running`, `completed`, or `failed`. |
| `path` | `Text` | Optional rendered file path. |
| `filename` | `String(512)` | Optional rendered filename. |
| `error` | `Text` | Optional render error. |

Relationship:

- Belongs to one `clip_candidates` row.

### `export_packs`

Export ZIP package records.

Key columns:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `String(36)` | Primary key UUID string. |
| `episode_id` | `String(36)` | Foreign key to `episodes.id`. |
| `status` | `String(64)` | Default `pending`; can become `running`, `completed`, or `failed`. |
| `path` | `Text` | Optional ZIP file path. |
| `filename` | `String(512)` | Optional ZIP filename. |
| `error` | `Text` | Optional export error. |
| `created_at` | `DateTime(timezone=True)` | Created timestamp. |
| `updated_at` | `DateTime(timezone=True)` | Updated timestamp. |

Relationship:

- Belongs to one `episodes` row.

## Notes

- Authentication is database-backed with the `users` table. Tokens are signed server-side and can be revoked in-process on logout.
- If the `users` table is empty, the first successful login with the configured local admin credentials can bootstrap the initial admin user.
- Episode history is user-scoped through `episodes.owner_user_id`. Authenticated users only list or access episodes they own, and child resources are checked through that episode ownership.
- The ownership migration assigns legacy episodes to the first existing user if a user exists; otherwise they stay unassigned until updated.
- Clip duration is computed from `clip_candidates.end_seconds - clip_candidates.start_seconds` in the API and render pipeline.
- FFmpeg media boundary refinement status is tracked in `episodes.media_analysis_status`; cached silence analysis JSON is stored on disk, not in the database.
- The optional Langfuse profile in Docker Compose has its own separate database containers and is not part of the AURORA PRISM application schema.
- Files themselves are stored on disk under `STORAGE_ROOT`; the database stores paths and metadata.
- Background audio transcription writes WhisperX sentence rows to `whisperx_segments`; pasted/uploaded text transcript sources write rows to `transcript_segments`.
- `transcript_words` is populated from WhisperX alignment and links through `transcript_words.whisperx_segment_id` to `whisperx_segments.id`; text transcript uploads normally leave the table empty.
- The `speaker` columns are optional. WhisperX diarization requires `WHISPERX_DIARIZE=true`, `WHISPERX_DIARIZE_MODEL`, and `HUGGINGFACE_TOKEN`. When enabled, speaker labels (e.g. `SPEAKER_00`) are stored in `whisperx_segments.speaker` — they are not embedded in the segment text. Three HuggingFace gated model licenses must be accepted before first use: [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1), [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0), [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1). Generate a token at https://huggingface.co/settings/tokens.
- Migration chain: `20260603_0017` adds `media_analysis_status` to `episodes`; `20260603_0018` adds `speaker` to `transcript_segments` and creates the initial `transcript_words` table; `20260604_0019` adds `whisperx_segments` and moves `transcript_words` from `segment_id` to `whisperx_segment_id`.
