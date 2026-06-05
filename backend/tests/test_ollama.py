"""
Manual test: verify Ollama returns structured JSON output compatible with the analysis pipeline.
Run with: python tests/test_ollama.py
Requires Ollama running locally with the configured model pulled.
"""

import json
from openai import OpenAI

OLLAMA_BASE_URL = "http://localhost:11434/v1"
OLLAMA_MODEL = "llama3.2"

SYSTEM_PROMPT = (
    "You are AURORA PRISM, a specialist B2B podcast editor. "
    "You only select outputs for YouTube Shorts. "
    "Optimize for educational hooks and viral potential. "
    "Review the provided transcript segments directly and independently choose the best moments. "
    "Selected timestamps must stay inside the transcript and must be grounded in the transcript text. "
    "Return valid JSON only."
)

USER_PROMPT = """Choose the best outputs for this exact section.
Rules:
- Return JSON with clips and summary fields.
- Each clip must include start_seconds, end_seconds, excerpt, reasoning, and platform_metadata for youtube_shorts with title, caption, and hashtags.
- Select directly from transcript.segments; do not rely on pre-selected candidate clips.
- Return exactly 1 clip.
- Each clip MUST be between 30 and 60 seconds long.
- Include platform_metadata only for youtube_shorts.

Section context:
  target_platform: youtube_shorts
  target_count: 1
  duration_min_seconds: 30
  duration_max_seconds: 60

Transcript:
{
  "source": "transcript_segments",
  "segment_count": 5,
  "duration_seconds": 180.0,
  "segments": [
    {"index": 0, "start_seconds": 0.0, "end_seconds": 35.0, "text": "Welcome to the podcast. Today we have a fascinating guest who has built three companies from scratch."},
    {"index": 1, "start_seconds": 35.0, "end_seconds": 75.0, "text": "The biggest mistake founders make is hiring too fast. You need to find people who are missionaries not mercenaries. That single insight saved my second company."},
    {"index": 2, "start_seconds": 75.0, "end_seconds": 110.0, "text": "We raised our Series A in 2019. The market was completely different back then. Interest rates were near zero and capital was cheap."},
    {"index": 3, "start_seconds": 110.0, "end_seconds": 145.0, "text": "AI is not replacing your job. AI is replacing people who do not use AI. That is the fundamental shift every professional needs to understand right now."},
    {"index": 4, "start_seconds": 145.0, "end_seconds": 180.0, "text": "My advice to any early stage founder: talk to 100 customers before writing a single line of code. Every single time I skipped this step I regretted it."}
  ]
}

Expected JSON shape:
{
  "clips": [
    {
      "start_seconds": <number>,
      "end_seconds": <number>,
      "excerpt": "<quoted text from transcript>",
      "reasoning": "<why this clip works>",
      "platform_metadata": {
        "youtube_shorts": {
          "title": "<title>",
          "caption": "<caption>",
          "hashtags": ["<tag1>", "<tag2>"]
        }
      }
    }
  ],
  "summary": "<brief summary of selections>"
}
"""


def test_structured_output():
    client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")

    print(f"Testing structured JSON output with model: {OLLAMA_MODEL}")
    print("-" * 60)

    clip_schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "clip_response",
            "schema": {
                "type": "object",
                "properties": {
                    "clips": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "start_seconds":      {"type": "number"},
                                "end_seconds":        {"type": "number"},
                                "excerpt":            {"type": "string"},
                                "reasoning":          {"type": "string"},
                                "platform_metadata": {
                                    "type": "object",
                                    "properties": {
                                        "youtube_shorts": {
                                            "type": "object",
                                            "properties": {
                                                "title":    {"type": "string"},
                                                "caption":  {"type": "string"},
                                                "hashtags": {
                                                    "type": "array",
                                                    "items": {"type": "string"},
                                                },
                                            },
                                            "required": ["title", "caption", "hashtags"],
                                        }
                                    },
                                    "required": ["youtube_shorts"],
                                },
                            },
                            "required": [
                                "start_seconds",
                                "end_seconds",
                                "excerpt",
                                "reasoning",
                                "platform_metadata",
                            ],
                        },
                    },
                    "summary": {"type": "string"},
                },
                "required": ["clips", "summary"],
            },
            "strict": True,
        },
    }

    response = client.chat.completions.create(
        model=OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_PROMPT},
        ],
        response_format=clip_schema,
        temperature=0.2,
        max_tokens=1200,
        extra_body={"think": False},
    )

    raw = response.choices[0].message.content
    print("Raw response:")
    print(raw)
    print("-" * 60)

    # Validate it parses as JSON
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"FAIL: Response is not valid JSON — {e}")
        return

    # Validate expected fields
    clips = parsed.get("clips")
    summary = parsed.get("summary")

    if not isinstance(clips, list) or len(clips) == 0:
        print("FAIL: 'clips' field missing or empty")
        return

    clip = clips[0]
    required_fields = ["start_seconds", "end_seconds", "excerpt", "reasoning", "platform_metadata"]
    missing = [f for f in required_fields if f not in clip]
    if missing:
        print(f"FAIL: Clip missing fields: {missing}")
        return

    start = clip["start_seconds"]
    end = clip["end_seconds"]
    duration = end - start
    if not (30 <= duration <= 60):
        print(f"WARN: Clip duration {duration:.1f}s is outside 30-60s window")
    else:
        print(f"OK: Clip duration {duration:.1f}s is within 30-60s window")

    pm = clip.get("platform_metadata", {})
    if "youtube_shorts" not in pm:
        print("FAIL: platform_metadata missing 'youtube_shorts' key")
        return

    ys = pm["youtube_shorts"]
    for key in ["title", "caption", "hashtags"]:
        if key not in ys:
            print(f"FAIL: youtube_shorts metadata missing '{key}'")
            return

    print(f"OK: Clip [{start}s → {end}s]")
    print(f"OK: Title: {ys['title']}")
    print(f"OK: Caption: {ys['caption'][:80]}...")
    print(f"OK: Hashtags: {ys['hashtags']}")
    print(f"OK: Summary: {summary}")
    print("-" * 60)
    print("PASS: Structured output is valid")




if __name__ == "__main__":
    test_structured_output()



# from openai import OpenAI

# client = OpenAI(
#     base_url="http://localhost:11434/v1",
#     api_key="ollama"
# )

# response = client.chat.completions.create(
#     model="qwen3.5",
#     messages=[
#         {"role": "user", "content": "Hello"}
#     ]
# )

# print(response.choices[0].message.content)