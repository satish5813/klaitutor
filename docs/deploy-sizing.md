# Server sizing and SLM capacity (draft, 2026-12-20)

What one server needs to run the app for a pilot, how many SLM (small language model) calls it must answer, and
every assumption behind the numbers. Measured figures say "measured"; everything else is an assumption to check on
the real server before learners use it. Nothing here has been deployed.

## 1. What runs where

| Part | Runs on the server? | Notes |
|---|---|---|
| Web (Next.js) | Yes | `next build && next start`, not the dev server. |
| API (FastAPI) | Yes | 2–4 uvicorn workers, no `--reload`. |
| Worker (Celery) + Redis | Yes | Course builds, reminders, purges. |
| PostgreSQL | Yes (or managed) | Demo database is 74 MB (measured). |
| Code runner | Yes | Separate container, no internet, 512 MB, 1 CPU (as in `docker-compose.yml`). |
| SLM (Qwen2.5-3B) | Yes, on a GPU | Learner chat, mistake summaries, "put it in words", Telugu translation. |
| Gemini (paid) | No, called over the internet | Course building only (notes, slides, mind maps, questions). Not called by learners. |
| Pictures (FLUX), voice (OmniVoice), diagrams (Mermaid) | No | Made offline on the Mac; the server only serves the finished files. |

## 2. Which learner actions call the SLM (from the code and the ledger)

Measured from `model_usage` on this Mac (170 local calls so far):

| Action | Template | Avg input tokens | Avg output tokens | Max input | Output cap |
|---|---|---|---|---|---|
| Ask the notes (chat) | `doubts` | 1,066 | 221 | 3,350 | 1,500 |
| My mistakes summary | `mistakes` | not yet logged | — | — | 900 |
| Topic marks "Put it in words" | `topic_view` | 677 | 122 | 914 | 400 |
| Telugu translation of an answer | `translate` | 357 | 17 | 662 | 120 |

Everything else learners do (notes, videos, pictures, practice, marks, progress) uses no model. 62 of 170 chat calls
were refused as "not in your notes" (measured), which still costs SLM time.

## 3. SLM speed measured on this Mac

Apple M4, 16 GB, Ollama `qwen2.5:3b` (4-bit, 2.1 GB, runs on the Mac GPU), prompt of 1,173 tokens, about 140 tokens out:

| Requests at once | Answers per minute | Average wait | Longest wait |
|---|---|---|---|
| 1 | 17.4 | 3.4 s | 3.6 s |
| 2 | 17.9 | 5.9 s | 6.9 s |
| 4 | 17.8 | 11.0 s | 14.1 s |

Generation speed is 42 tokens/s for one answer. Ollama on this Mac answers one request at a time, so more users only
make the queue longer. At the real average answer length (221 tokens) the Mac does about **11 chat answers per
minute**. That is enough for a demo or about 50 learners, not for a class at exam time.

## 4. Load assumptions (change these to your numbers)

| # | Assumption | Value |
|---|---|---|
| A1 | Learners enrolled | 500 / 2,000 / 10,000 (three scenarios) |
| A2 | Share who study on a given day | 40% |
| A3 | SLM calls per active learner per day | 7 (5 chat questions, 1 mistakes summary, 1 "put it in words") |
| A4 | Share of a day's calls in the busiest hour | 20% (evening before a test) |
| A5 | Burst factor inside that hour | 2× (the busiest minute is twice the hour's average) |
| A6 | Average answer length | 221 tokens out, 1,066 in (measured, chat) |
| A7 | Acceptable wait for one answer | 10 s typical, 20 s at peak |
| A8 | Paid AI is off for learners | Yes, only the local SLM answers learners |

Resulting SLM load:

| Learners (A1) | Calls per day | Calls in peak hour | Calls in peak minute |
|---|---|---|---|
| 500 | 1,400 | 280 | ~9 |
| 2,000 | 5,600 | 1,120 | ~37 |
| 10,000 | 28,000 | 5,600 | ~187 |

Formula: day = learners × 0.40 × 7; peak hour = day × 0.20; peak minute = peak hour ÷ 60 × 2.

## 5. What hardware serves that load

| Option | Answers per minute (221-token answers) | Covers | Basis |
|---|---|---|---|
| This Mac (M4, Ollama) | ~11 | ~50 learners | measured |
| CPU-only server, 16 cores | ~3–5 | demo only | assumption: 10–20 tokens/s, one at a time |
| 1 × NVIDIA L4 24 GB, vLLM | ~250–500 | 10,000 learners | assumption: 1,000–2,000 tokens/s total with batching |
| 1 × NVIDIA A10G / L40S | higher than L4 | 10,000+ | assumption |

Recommended pilot server (assumption, to be measured):

| Item | Size | Runs | Basis |
|---|---|---|---|
| App server | 8 vCPU, 32 GB RAM, 200 GB SSD | Web, API (4 workers), worker, Redis, PostgreSQL, runner | assumption |
| SLM | 1 × NVIDIA L4 24 GB | Qwen2.5-3B-Instruct on vLLM (can share the app machine if it has the GPU) | assumption |
| Media storage | ~300 MB per course release; plan 1–2 GB per course per year | Videos and pictures | measured: 248 videos = 1.1 GB over four copied releases |

## 6. Bandwidth

Measured file sizes (demo release 14):

| Item | Count | Average | Largest | Basis |
|---|---|---|---|---|
| Whiteboard video (MP4) | 62 | 4.93 MB, 98 s, ~400 kbps | 7.26 MB, 444 kbps | measured |
| Picture / diagram (PNG) | 124 | 141 KB | 326 KB | measured |
| SLM chat answer | — | ~5 KB | — | assumption (JSON text) |
| YouTube videos | 3 | — | — | streamed from YouTube, not from our server |

Assumptions:

| # | Assumption | Value |
|---|---|---|
| B1 | Videos watched per active learner per day | 2 |
| B2 | Pictures opened per active learner per day | 6 |
| B3 | App pages and API per active learner per day | 3.5 MB (first load ~1.5 MB of scripts and fonts, then ~40 views × 50 KB) |
| B4 | Learners online at the same time in the busiest hour | 20% of that day's active learners |
| B5 | Of those online, watching a video at the same moment | 30% |
| B6 | Other traffic per online learner | 0.1 Mbps |
| B7 | Headroom for bursts | 2× |

Per active learner per day: 2 × 4.93 MB + 6 × 0.141 MB + 3.5 MB ≈ **14.4 MB**.

| Learners | Active per day (40%) | Data out per day | Data out per month (30 days) | Online at peak | Watching video at peak | Peak bandwidth needed (with 2× headroom) | Suggested port |
|---|---|---|---|---|---|---|---|
| 500 | 200 | 2.9 GB | ~90 GB | 40 | 12 | ~20 Mbps | 50 Mbps |
| 2,000 | 800 | 11.5 GB | ~350 GB | 160 | 48 | ~75 Mbps | 100 Mbps |
| 10,000 | 4,000 | 58 GB | ~1.7 TB | 800 | 240 | ~380 Mbps | 500 Mbps–1 Gbps, or a CDN for videos |

Formula: peak Mbps = (watching × 0.45 Mbps + online × 0.1 Mbps) × 2.

Other cases:

| Case | Need | Basis |
|---|---|---|
| A lab of 60 learners pressing play together | ~27 Mbps for that minute (60 × 0.45) | assumption |
| Data coming in (uploads, assignments) | small; uploads are capped at 25 MB per file | code (`max_upload_mb`) |
| Server to Gemini (course building only) | under 1 Mbps | ~426 calls per course |
| Copying a course's media to the server once | ~320 MB per release (305 MB videos + 17 MB pictures) | measured |

Most of the traffic is video. Above about 2,000 learners, putting the MP4 files behind a CDN or the campus cache cuts
the server's bandwidth to roughly the "other traffic" part.

## 7. Changes needed before going live

| # | Change | Why | Status |
|---|---|---|---|
| 1 | Serve the SLM concurrently: `OLLAMA_NUM_PARALLEL` 4–8 on a GPU, or an OpenAI-compatible call in `gateway._local` for vLLM | Ollama here answers one request at a time | not done |
| 2 | Context length 8,192 | Ollama runs with 4,096; longest prompt seen 3,350 in + up to 1,500 out | not done |
| 3 | Move the paid-call rate limit (`gateway._rate_ok`, 30/min per process) to Redis | Several API workers each count separately | not done |
| 4 | Decide on the tuned SLM (`var/slm/adapter2`) | Base model is served by decision; tuned needs merge and a fresh check | decided: base |
| 5 | Production settings: `DEMO_QUICK_LOGIN` off, `COOKIE_SECURE=true`, strong `RUNNER_TOKEN`, HTTPS, private network for API and runner | Security | not done |
| 6 | Measure on the real server: `scripts/load.py` for pages, concurrent chat test for the SLM | All server figures above are assumptions | not done |

## 8. Paid AI (Gemini) for course building

| Item | Value | Basis |
|---|---|---|
| Cost to build one course (38 topics + 24 earlier topics) | ₹639.69 | measured, ledger |
| Calls | 426 | measured |
| Called by learners? | No | code: learner actions use only the SLM |
| How to budget | Per course built or rebuilt, not per learner | — |
| Caps and kill switch | Reports → Costs | — |

## 9. Not covered

| Not sized |
|---|
| Voice answers |
| Live proctoring video at scale |
| More than one course |
| Multi-server setups |
