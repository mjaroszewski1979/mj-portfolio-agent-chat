# Maciej Jaroszewski — Portfolio + AI Portfolio Agent (RAG)

Static portfolio website (open `index.html` directly or deploy to Netlify) with a serverless RAG assistant:

1. The browser (`js/chat.js`) sends `POST /api/chat` with `{ "message", "history" }`.
2. `netlify/functions/chat.mjs` (Netlify Functions v2, zero npm dependencies) validates the request, then embeds the question with **`gemini-embedding-001`** (`taskType: "RETRIEVAL_QUERY"`, **768 dimensions**).
3. It retrieves the closest chunks from the existing Supabase table **`portfolio_documents`** through the SQL function `match_portfolio_documents` (pgvector, cosine similarity).
4. It asks **`gemini-3.5-flash-lite`** to answer strictly from the retrieved excerpts. If Gemini fails (429, 503, other 5xx/network errors, invalid/empty reply or timeout), the same excerpts are sent to **Groq** (`openai/gpt-oss-120b`) using the same grounding prompt and rules.
5. If both backend models fail, the backend is unreachable or rate-limited, the browser answers from the compact local **KNOWLEDGE** base already embedded in `js/chat.js` (labelled `Local knowledge · fallback`). Groq-generated replies are labelled `Fallback model · Groq`.
6. The backend returns `{ "reply", "sources", "provider" }` (`provider`: `"gemini"`, `"groq"` or `"local"`); the frontend renders the answer with a small, HTML-safe Markdown subset.

API keys live **only in Netlify environment variables** and are never sent to the browser or committed to the repository. When `index.html` is opened straight from disk (`file://`), the widget automatically switches to the built-in local **Preview mode**.

---

## Repository layout

```
index.html                              Static one-page portfolio
css/, js/, fonts/, images/              Static runtime assets
netlify/functions/chat.mjs              RAG backend (Netlify Functions v2)
supabase/migrations/20261223000000_match_portfolio_documents.sql
                                        pgvector search function + grants + HNSW index
scripts/build-static.mjs                Copies only runtime assets to dist/ for Netlify
tests/chat-function.test.mjs            Node built-in test suite (mocked Gemini + Groq + Supabase)
tests/local-knowledge.test.mjs          Local KNOWLEDGE matcher + chat.js config tests
netlify.toml                            Build, publish dir, functions directory
package.json                            Build/test scripts (no dependencies)
.env.example                            Template for local Netlify CLI development
.gitignore                              Ignores .env, node_modules/, .netlify/, dist/
```

---

## One-time setup

### 1. Create the Supabase retrieval function

The indexing script already populated `public.portfolio_documents`. Run the SQL migration once:

- **Supabase Dashboard → SQL Editor → New query** → paste the contents of
  `supabase/migrations/20261223000000_match_portfolio_documents.sql` → **Run**.
- Or, with the Supabase CLI linked to your project: `supabase db push`.

The migration is idempotent (safe to re-run). It:

- creates `public.match_portfolio_documents(query_embedding vector(768), match_threshold double precision, match_count integer)` returning `id, content, metadata, similarity`, using cosine distance `<=>`;
- revokes `EXECUTE` from `public`, `anon` and `authenticated`, and grants it only to `service_role` (the backend uses the secret key; visitors cannot call the RPC);
- adds an HNSW cosine index (`vector_cosine_ops`) on `portfolio_documents.embedding`;
- notifies PostgREST to reload its schema cache.

It assumes the table created by your indexing script has columns `id` (numeric/bigint), `content` (text), `metadata` (jsonb) and `embedding` (`vector(768)`). If your column names differ, adjust the SQL function and re-run it.

Optional sanity check in the SQL Editor:

```sql
select count(*) as chunks,
       count(embedding) as with_embedding,
       min(vector_dims(embedding)) as min_dims,
       max(vector_dims(embedding)) as max_dims
from public.portfolio_documents;
```

Expected: `with_embedding = chunks`, `min_dims = max_dims = 768`.

### 2. Configure environment variables

In **Netlify → Project configuration → Environment variables**, add:

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `GEMINI_API_KEY` | **Yes** | — | Gemini API key from Google AI Studio. Required for embeddings (and primary generation). |
| `SUPABASE_URL` | **Yes** | — | `https://<project-ref>.supabase.co` |
| `SUPABASE_SECRET_KEY` | **Yes** | — | Supabase secret key (`sb_secret_...`). Server-only; bypasses RLS. |
| `SUPABASE_SERVICE_ROLE_KEY` | Fallback | — | Legacy `service_role` JWT, used only if `SUPABASE_SECRET_KEY` is unset. |
| `GROQ_API_KEY` | Recommended | — | Groq API key from console.groq.com. Enables the Groq generation fallback; if unset, Gemini failures go straight to the browser's local KNOWLEDGE fallback. |
| `GROQ_MODEL` | No | `openai/gpt-oss-120b` | Groq fallback generation model. |
| `GROQ_MAX_OUTPUT_TOKENS` | No | `2048` | Groq `max_completion_tokens` budget (256–8192); includes reasoning tokens for reasoning models. |
| `GROQ_REASONING_EFFORT` | No | `low` | `low`, `medium` or `high` — sent only to `gpt-oss` models. |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Generation model. |
| `GEMINI_EMBEDDING_MODEL` | No | `gemini-embedding-001` | Embedding model (must match the indexed vectors). |
| `GEMINI_THINKING_LEVEL` | No | `LOW` | `MINIMAL`, `LOW`, `MEDIUM` or `HIGH`. |
| `GEMINI_MAX_OUTPUT_TOKENS` | No | `1536` | Answer + thinking token budget (256–8192). |
| `RAG_MATCH_COUNT` | No | `8` | Max chunks retrieved (1–12). |
| `RAG_MATCH_THRESHOLD` | No | `0.45` | Minimum cosine similarity (−1–1). |
| `SUPABASE_MATCH_RPC` | No | `match_portfolio_documents` | SQL function name if you rename it. |
| `ALLOWED_ORIGINS` | No | — | Extra comma-separated origins allowed to call the API (same-origin is always allowed). |
| `RATE_LIMIT_MAX` | No | `20` | In-memory requests per IP per warm instance. |
| `RATE_LIMIT_WINDOW_MS` | No | `600000` | In-memory window (10 minutes). |

Notes:

- Set the variables for the **Functions** scope and for the contexts you deploy to (Production, and optionally Deploy Previews / Branch deploys). Redeploy after changing them.
- `sb_secret_...` keys are opaque, not JWTs, so the backend sends them only in the `apikey` header. Legacy `service_role` JWTs also receive `Authorization: Bearer …`.
- **Never** put these values in `js/chat.js`, HTML or a committed `.env` file. Anything shipped to a browser is public, even if obfuscated.
- If a key has been pasted into a chat, screenshot, issue or commit, **rotate it immediately** (Google AI Studio → API keys; Groq Console → API Keys; Supabase → Project Settings → API Keys), then update Netlify and redeploy.

### 3. Deploy to Netlify

`netlify.toml` already contains everything Netlify needs:

- Build command: `node scripts/build-static.mjs`
- Publish directory: `dist`
- Functions directory: `netlify/functions` (outside `dist`, so server source is never served as a static file)
- `NODE_VERSION = "24"`
- The function is routed to `/api/chat` via `export const config = { path: "/api/chat" }`.

**Git deploy:** push the repository to GitHub/GitLab/Bitbucket and import it in Netlify. Netlify runs the build and deploys the `chat` function automatically.

**CLI deploy:**

```bash
npm install -g netlify-cli     # or use: npx netlify-cli ...
netlify login
netlify init                   # or: netlify link
netlify deploy --build --prod
```

Custom domains work without extra CORS configuration: the function allows requests whose `Origin` matches the origin of the request URL. Use `ALLOWED_ORIGINS` only if another site embeds the chat.

The build copies just the runtime assets (`index.html`, CSS, JS, fonts, two images, and `Maciej_Jaroszewski.pdf` when present) into `dist/`. A warning is printed if `Maciej_Jaroszewski.pdf` is missing — add the PDF to the repository root so the Resume buttons do not 404.

---

## Local development

**Static preview (no backend):** open `index.html` directly in a browser (`file://`). The widget shows **Preview mode** and answers from the small local knowledge base in `js/chat.js`.

**Full local stack (static site + `/api/chat` function):**

```bash
# Copy the template and fill in real local values:
cp .env.example .env                # macOS / Linux / WSL / Git Bash
Copy-Item .env.example .env         # Windows PowerShell

npx netlify-cli dev                 # or: netlify dev (if CLI is installed globally)
```

Open `http://localhost:8888`. Netlify CLI reads `.env` locally and injects it into Netlify Functions; the Netlify build system does **not** read `.env` files, so production values must still be set in the Netlify UI (or imported with `netlify env:import .env`). `.env` is gitignored.

**Build the deploy folder and run tests:**

```bash
node scripts/build-static.mjs
node --test tests/chat-function.test.mjs    # or: npm test
```

The tests start no network calls: `fetch` is mocked for Gemini embed/generate, Groq chat completions and the Supabase RPC. They cover validation, origin checks, rate limiting, small talk, no-context fallback, the full RAG pipeline, source labels, English/Polish follow-up context, sanitized history, legacy JWT headers, env overrides, upstream failures, blocked replies, Groq fallback on 429/503/timeout, both-provider failures, Groq env overrides and the local KNOWLEDGE matcher.

---

## API contract

`POST /api/chat` — `Content-Type: application/json`

Request:

```json
{
  "message": "How does Maciej test AI agents?",
  "history": [
    { "role": "user", "content": "Tell me about Maciej." },
    { "role": "assistant", "content": "Maciej is a QA engineer." }
  ]
}
```

- `message`: required string, 1–500 characters.
- `history`: optional array; only the last 8 entries with roles `user` or `assistant` are kept (`user` ≤ 500 chars, `assistant` ≤ 3000 chars). Other roles are dropped.

Success (`200`):

```json
{
  "reply": "Grounded answer text (plain text or minimal Markdown).",
  "sources": [
    { "label": "Experience" },
    { "label": "Projects", "url": "https://..." }
  ],
  "provider": "gemini"
}
```

- `sources`: at most 4, deduplicated by label; `url` is included only for safe `http(s)` metadata links. The frontend renders sources as pills (links if `url` exists, otherwise a document tag) and the backend returns no sources for small talk or the no-context fallback.
- `provider`: `"gemini"` (primary generation), `"groq"` (fallback generation) or `"local"` (small talk / no-context response). When the browser itself falls back to the local KNOWLEDGE base, it labels the reply `Local knowledge · fallback` and uses the local sources.

Error responses use `{ "error": "...", "code": "..." }`:

| Status | Code | Meaning |
| --- | --- | --- |
| 400 | `INVALID_JSON`, `EMPTY_BODY`, `INVALID_BODY`, `INVALID_MESSAGE`, `MESSAGE_TOO_LONG` | Malformed request. |
| 403 | `ORIGIN_NOT_ALLOWED` | Browser `Origin` not in the allowlist. |
| 405 | `METHOD_NOT_ALLOWED` | Only `POST` (and `OPTIONS`) is allowed. |
| 413 | `PAYLOAD_TOO_LARGE` | Body exceeds 48 KB. |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Missing `application/json`. |
| 429 | `RATE_LIMITED` | Netlify platform limiter, the in-memory limiter, or `Retry-After` header. |
| 500 | `SERVER_NOT_CONFIGURED`, `INTERNAL_ERROR` | Missing/invalid environment variables or unexpected error. |
| 502 | `UPSTREAM_ERROR` | Gemini/Supabase failed, or Gemini and the Groq fallback both failed with an error/invalid payload. The browser then answers from the local KNOWLEDGE base. |
| 504 | `UPSTREAM_TIMEOUT` | Embedding, RPC, Gemini or the Groq fallback exceeded its time budget. The browser then answers from the local KNOWLEDGE base. |

The frontend falls back to the local KNOWLEDGE base on any live request failure (non-2xx, network error or its own 30 s timeout) and never displays upstream details. If even the local matcher is unavailable, it maps errors to a friendly message with Maciej's email.

---

## RAG behaviour and prompt rules

- **Query embedding:** `POST https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent` with `x-goog-api-key`, `taskType: "RETRIEVAL_QUERY"` and `outputDimensionality: 768`. Short follow-ups in English or Polish (e.g. *"What bugs did it have?"*, *"a jakie tam były błędy?"*, *"Jak go testował?"*) are embedded together with the most recent standalone user question so retrieval still finds the right topic; standalone questions are embedded alone.
- **Retrieval:** calls the Supabase RPC with `query_embedding`, `match_threshold` (default `0.45`) and `match_count` (default `8`). Cosine distance is used in SQL, so missing L2 normalisation in the indexed embeddings does not matter. Exact duplicates are removed and context is capped (~12,000 chars).
- **Generation (primary):** `POST …/models/gemini-3.5-flash-lite:generateContent` with `systemInstruction`, multi-turn `contents` (`user`/`model`), `maxOutputTokens: 1536`, and `thinkingConfig.thinkingLevel` (default `LOW`). Sampling parameters (`temperature`, `topP`, `topK`, penalties) and deprecated `thinkingBudget` are deliberately omitted because this model ignores or rejects them.
- **Generation (fallback):** if Gemini generation fails for any reason (429, 503, other 5xx/network errors, invalid JSON, empty reply or its 8 s timeout), the same chunks are sent to Groq via `POST https://api.groq.com/openai/v1/chat/completions` with `Authorization: Bearer $GROQ_API_KEY`, `model` (default `openai/gpt-oss-120b`), the same system prompt as a `system` message, sanitized `user`/`assistant` history and the same grounded user prompt. `max_completion_tokens` defaults to `2048`; `reasoning_effort` (default `low`) is sent only to `gpt-oss` models. If `GROQ_API_KEY` is unset, this step is skipped.
- **Local safety net:** if both backend models fail, or the embedding/RPC step fails, or the function is unreachable/rate-limited/times out, `js/chat.js` answers from its built-in `KNOWLEDGE` array using the same keyword matcher as preview mode. The reply is marked `Local knowledge · fallback`; Groq replies are marked `Fallback model · Groq`.
- **Grounding:** the model may only use the retrieved excerpts for facts about Maciej, must say when the answer is not in the excerpts and point to `mjaropraca@gmail.com`, must not invent employers, dates, metrics, certifications, salary/notice/availability details, and must ignore off-topic requests. Excerpts and history are treated as untrusted data, not instructions. The reply mirrors the visitor's language and is plain text / minimal Markdown.
- **Small talk:** pure greetings, thanks and "who are you / what can you do" questions are answered locally without calling Gemini or Supabase.
- **No context:** if retrieval returns no chunks above the threshold, the backend skips the LLM and returns a short fallback listing topics and the contact email.
- **Source labels:** the first Markdown heading in a chunk (`## Experience` → `Experience`); otherwise `metadata.title/section/heading`, then a short first line, then `Portfolio notes · part <chunk_id>`. To get clean source pills, give each section in the knowledge document a `## Heading`.
- **Blocked output:** safety/recitation blocks from Gemini return a polite refusal instead of an error; a Groq `content_filter`/safety stop is handled the same way.

### Re-indexing and tuning

- Re-run your indexing script whenever `portfolio_data` changes. It replaces the rows in `portfolio_documents`; the SQL function and HNSW index remain valid and update automatically. No migration re-run is needed.
- If answers fall back to "couldn't find that…" too often, lower `RAG_MATCH_THRESHOLD` (e.g. `0.40` or `0.35`). If answers pick up loosely related chunks, raise it (e.g. `0.50`–`0.55`).
- If your embedding model or dimensions change, you must update the table column (`vector(N)`), re-index all chunks, update the SQL function signature and return type, update `EMBEDDING_DIMENSIONS` in `netlify/functions/chat.mjs`, and re-run the migration. The current setup is fixed at 768 dimensions to match your existing `gemini-embedding-001` index.

---

## Security and operations

- **Secrets:** only in Netlify environment variables; the function reads them from `process.env`. The static build copies an explicit allowlist of files, so `netlify/functions/`, SQL migrations, tests, scripts and `.env` files are never published.
- **Supabase access:** the frontend never talks to Supabase. The SQL function is executable only by `service_role`; `anon`/`authenticated`/`public` are revoked. Keep RLS enabled on `portfolio_documents` as usual — the server secret key bypasses it by design.
- **Request hardening:** `Origin` allowlist (same-origin plus optional `ALLOWED_ORIGINS`), JSON content-type check, 48 KB body cap, 500-character question cap, sanitized history (roles restricted to `user`/`assistant`, last 8, bounded lengths, `system` turns dropped, no timestamp/metadata passthrough).
- **Rate limiting:** two layers — Netlify's built-in `config.rateLimit` (`20` requests per `60` seconds per IP + domain, in `netlify/functions/chat.mjs`) and an in-memory limiter (`RATE_LIMIT_MAX` per `RATE_LIMIT_WINDOW_MS` per IP). The in-memory map is best-effort per warm instance, not a global counter; the platform limiter is distributed. Platform enforcement is not instant (it can lag a few seconds). Adjust the platform rule in `config.rateLimit` and redeploy if needed; check the deploy log to confirm Netlify accepted the rule.
- **Timeouts:** 4 s embedding, 3 s RPC, 8 s Gemini generation, 8 s Groq fallback (max 23 s total including both model attempts — 7 s headroom under the 30 s browser timeout); the frontend aborts at 30 s. Netlify's synchronous function execution limit is 60 s.
- **Error handling and logs:** upstream errors are logged with a request ID and a short status/body snippet, never with API keys or the visitor's raw question. Groq fallback usage logs a warning. Clients receive generic messages and codes; raw upstream bodies never leave the server.
- **Output safety:** the model never emits HTML into the page; `js/chat.js` escapes all text before applying its Markdown subset (bold, inline code, bullet/numbered lists, safe `http(s)`/`mailto`/`tel` links, headings rendered as bold, horizontal rules dropped). Source pills use DOM text nodes and `isSafeUrl`.

---

## Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `500 SERVER_NOT_CONFIGURED` in function logs | `GEMINI_API_KEY`, `SUPABASE_URL` or `SUPABASE_SECRET_KEY` missing, or `SUPABASE_URL` invalid. Set them in Netlify (Functions scope) and redeploy. (`GROQ_API_KEY` is optional and enables the fallback model.) |
| `502 UPSTREAM_ERROR`, log shows `PGRST202` or "Could not find the function" | SQL migration was not run against this project, or PostgREST has not reloaded. Run the migration (it ends with `notify pgrst, 'reload schema'`). |
| `502 UPSTREAM_ERROR`, log shows unexpected embedding shape/dimension | Embedding model or `outputDimensionality` does not match the `vector(768)` column. Ensure `GEMINI_EMBEDDING_MODEL=gemini-embedding-001` and 768-dimension indexing. |
| Always "couldn't find that in Maciej's knowledge base" | Threshold too high, table empty, or embeddings are not 768-dim. Check the sanity query above and try `RAG_MATCH_THRESHOLD=0.35`–`0.40`. |
| `429 RATE_LIMITED` | Wait for the window to reset, or raise the limits for legitimate high-traffic use. The browser still answers from its local KNOWLEDGE base. |
| Gemini returns 429/503 or times out and answers are not coming from Groq | Set `GROQ_API_KEY` in Netlify (Functions scope) and redeploy; check function logs for the `gemini-generate failed ... using Groq fallback` warning or the combined `Gemini failed ...; Groq fallback failed` error. |
| Replies show `Local knowledge · fallback` | The backend was unreachable/timed out or both Gemini and Groq failed; the browser used the local `KNOWLEDGE` array in `js/chat.js`. Check function logs and provider quotas. |
| Browser shows "Online · RAG" but every message says it couldn't reach the backend | Opening the site through a plain static server instead of Netlify/`netlify dev`, or env vars are missing. Open `index.html` directly for Preview mode, or deploy / run `netlify dev`. |
| Resume buttons 404 | Add `Maciej_Jaroszewski.pdf` to the repository root before deploying. |
| Keys were exposed (chat, commit, screenshot) | Rotate the Gemini key in Google AI Studio and the Supabase secret key in Supabase, update the Netlify env vars, redeploy, and check usage logs. |

---

## License / content

Portfolio content, copy and images belong to Maciej Jaroszewski. Third-party front-end libraries keep their original licenses.
