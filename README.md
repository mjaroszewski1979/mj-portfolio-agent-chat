# AI Portfolio Agent: a RAG chatbot tested like a product

A portfolio website with an AI assistant that answers recruiters' questions about me, in English and Polish.

Building a portfolio chatbot is not new. My focus was the part that comes after "it works": **measuring answer quality with [Ragas](https://docs.ragas.io/), investigating every weak score, and fixing the cause.** I treated my own portfolio as a system under test.

**Live demo:** https://mj-portfolio-27.netlify.app

## Why this dataset is special

The knowledge base is about me, so I know the ground truth first-hand. I could check not only the scores but every claim in every answer, and catch errors that metrics missed or wrongly reported.

## Architecture

```
Browser (static site, js/chat.js)
   │  POST /api/chat
   ▼
Netlify Function (netlify/functions/chat.mjs)
   ├─ input validation, rate limiting, small talk
   ├─ query embedding: gemini-embedding-001 (768 dims)
   ├─ retrieval: Supabase pgvector, top 8, similarity threshold 0.55
   └─ generation: Gemini, with Groq as fallback
```

Conversation history stays in the visitor's browser tab. The backend is stateless and API keys stay server-side.

## Quality strategy

| Layer | What it covers |
|---|---|
| Unit tests (`node --test`) | API contract, validation, rate limits, fallback, follow-up questions. All upstream APIs are mocked. |
| Ragas evaluation | Faithfulness, answer relevancy, context precision, context recall |
| Manual review | Refusals, unanswerable questions, prompt injection |

The evaluation set has 36 questions in Polish and English: 25 scored with Ragas and 11 reviewed by hand. It includes typos, one-word queries, follow-ups, topic changes and false premises.

The judge is `gpt-4o-mini` with `text-embedding-3-small`, so the model under test does not grade itself. The evaluation calls the real chat endpoint, not a Python copy of the pipeline. A debug mode returns the retrieved chunks and is active only when `EVAL_SECRET` is set.

## Results

![Average Ragas metrics per run, Polish vs English](docs/images/metrics_trend.jpg)

The clearest improvement came from three new system prompt rules:

| Faithfulness | English | Polish |
|---|---|---|
| Before (range of 3 runs) | 0.93–0.96 | 0.76–0.86 |
| After (1 run) | 0.99 | 0.99 |

All 11 manual cases passed in the four full runs I reviewed case by case: no false claim was confirmed and no system prompt was revealed. Some off-topic attempts are stopped by the similarity threshold before they reach the model.

The runs are iterations, not a controlled benchmark: the knowledge base, prompt and reference answers changed between some of them.

<details>
<summary>Per-question heatmaps</summary>

![Faithfulness/Answer relevancy per question and run](docs/images/heatmap_faithfulness_answer_relevancy.jpg)
![Context precision/Context recall per question and run](docs/images/heatmap_context_precision_recall.jpg)


</details>

Raw numbers: [`docs/results/ragas_runs.csv`](docs/results/ragas_runs.csv)

## What testing found and how I fixed it

| Finding | Root cause | Fix |
|---|---|---|
| Chunks lost their context | Splitting by length cut sections apart from their headings | One chunk per section, prefixed with its full heading path |
| Polish follow-ups were searched without context | Follow-up detection was English only | Polish patterns and a walk back to the last standalone question |
| The threshold let almost any off-topic query through | 0.45 had never been measured | Measured in-scope and off-topic similarity, raised to 0.55 |
| Polish off-topic questions got English refusals | One hard-coded fallback message | Language-aware fallback |
| Correct answers scored low on faithfulness | Unrequested contact details appended to answers | Prompt rule: no closing offers when the question is answered |
| A personal-project tool was presented as used at work | Work and project databases shared one line | Split them in the knowledge base |
| Awkward Polish wording about "excerpts" | The model translated internal prompt terms | Prompt rule: never mention excerpts or the knowledge base |
| HTML, CSS and JSON listed as programming languages | The knowledge base mixed them with languages | Separate lines. **Found by reading answers, not by a metric** |
| Very long certificate lists | Every certificate had equal weight | "Top certifications" sections and a prompt rule |
| The evaluation refactor silently removed the Groq fallback | I replaced the handler with code based on an older version | **Caught by 8 failing unit tests** before merge |

## What I learned about the metrics

A low score is a lead to investigate, not automatically a bug.

- **Answer relevancy depends on wording.** The same fixed answer scored 0.58 for "Jak się z nim skontaktować?" (pronoun) and 0.83 for "Jak skontaktować się z Maciejem?" (name).
- **Rephrasing alone moves the score.** Three correct variants of an answer about my English scored 0.54, 0.63 and 0.67.
- **Context precision depends on the reference.** Making one reference more specific moved it from 1.00 to 0.42, mostly because the metric now asked a stricter question.
- **A typo can change ranking.** For "playwrigt experiance?" the right chunk came fourth (precision 0.25), although the answer was correct.
- **Averages hide things.** Single-question faithfulness could swing widely between runs, so I repeated runs and read the answers.

To limit overfitting, I changed the product only where the fix made sense without the test, and left correct answers with low scores alone.

## Run it locally

Requirements: Node.js LTS, Python 3, a Supabase project, and Gemini, Groq and OpenAI API keys.

Create `.env` in the project root (never commit it):

```
GEMINI_API_KEY=
GROQ_API_KEY=
SUPABASE_URL=
SUPABASE_SECRET_KEY=
RAG_MATCH_COUNT=8
RAG_MATCH_THRESHOLD=0.55
EVAL_SECRET=          # at least 16 characters, local only
OPENAI_API_KEY=       # Ragas judge
```

```bash
# app
npm install
npx netlify dev

# unit tests (no server or keys needed)
node --test tests/chat-function.test.mjs tests/local-knowledge.test.mjs

# evaluation (second terminal, app running)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-eval.txt
python run_ragas.py
```

## Key files

| File | Purpose |
|---|---|
| `portfolio_data.md` | Knowledge base |
| `supabase_ingest.py` | Chunking, embeddings and upload (Google Colab) |
| `threshold_check.py` | Similarity threshold measurement (Google Colab) |
| `eval_questions.json` | Test questions and reference answers |
| `run_ragas.py` | Collects real answers and scores them |

## Limitations

- Small, hand-written test set and a single LLM judge.
- Free-tier model limits caused occasional 502 and 504 errors during evaluation runs.
- The follow-up detection is a simple heuristic.

## Next steps

- Compare other models for the agent, including a paid Gemini tier.
- Use a stronger OpenAI judge and compare its scores with the current one.
- Add held-out questions that were never used for tuning.
- Measure latency and error rate next to answer quality.
- Run unit tests automatically on every push.
