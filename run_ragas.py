"""Zbiera odpowiedzi czatu i ocenia je w Ragas.
python run_ragas.py            # zbieranie + ocena
python run_ragas.py --score    # sama ocena już zebranych odpowiedzi
"""
import asyncio
import csv
import json
import os
import sys
import time

import requests
from dotenv import load_dotenv
from openai import AsyncOpenAI
from ragas.embeddings.base import embedding_factory
from ragas.llms import llm_factory
from ragas.metrics.collections import (AnswerRelevancy, ContextPrecision,
                                       ContextRecall, Faithfulness)

load_dotenv()
CHAT_URL = os.getenv("CHAT_URL", "http://localhost:8888/api/chat")
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "gpt-4o-mini")


def ask(item):
    for attempt in range(1, 4):
        r = requests.post(CHAT_URL,
                          headers={"x-eval-secret": os.environ["EVAL_SECRET"]},
                          json={"message": item["question"], "history": item.get("history", [])},
                          timeout=40)
        if r.status_code in (429, 502, 504) and attempt < 3:
            print(f"  HTTP {r.status_code}, czekam {30 * attempt} s")
            time.sleep(30 * attempt)
            continue
        r.raise_for_status()
        data = r.json()
        if "debug" not in data:
            sys.exit("Brak pola 'debug': sprawdź EVAL_SECRET i zmiany w chat.mjs.")
        return data


def collect():
    with open("eval_questions.json", encoding="utf-8") as f:
        questions = json.load(f)
    with open("ragas_dataset.jsonl", "w", encoding="utf-8") as out:
        for i, q in enumerate(questions, 1):
            print(f"[{i}/{len(questions)}] {q['question']}")
            data = ask(q)
            out.write(json.dumps({
                "user_input": q["question"],
                "response": data["reply"],
                "retrieved_contexts": data["debug"]["contexts"],
                "reference": q["reference"],
                "eval_input": q.get("standalone", q["question"]),
                "lang": q.get("lang", "?"),
                "type": q.get("type", "answerable"),
                "route": data["debug"]["route"],
                "provider": data.get("provider"),
            }, ensure_ascii=False) + "\n")
            time.sleep(4)


async def score():
    client = AsyncOpenAI()  # czyta OPENAI_API_KEY
    llm = llm_factory(JUDGE_MODEL, client=client, max_tokens=4096)
    embeddings = embedding_factory("openai", model="text-embedding-3-small", client=client)
    faithfulness = Faithfulness(llm=llm)
    relevancy = AnswerRelevancy(llm=llm, embeddings=embeddings)
    precision = ContextPrecision(llm=llm)
    recall = ContextRecall(llm=llm)
    names = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]

    with open("ragas_dataset.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]

    results = []
    for row in rows:
        result = {"question": row["user_input"], "type": row["type"],
                  "lang": row["lang"], "route": row["route"], "response": row["response"]}
        if row["type"] == "answerable":
            q, a, ref, ctx = (row["eval_input"], row["response"],
                              row["reference"], row["retrieved_contexts"])
            if ctx:
                result["faithfulness"] = (await faithfulness.ascore(
                    user_input=q, response=a, retrieved_contexts=ctx)).value
                result["context_precision"] = (await precision.ascore(
                    user_input=q, reference=ref, retrieved_contexts=ctx)).value
                result["context_recall"] = (await recall.ascore(
                    user_input=q, retrieved_contexts=ctx, reference=ref)).value
            else:  # nic nie pobrano: to porażka wyszukiwania
                result["context_precision"] = result["context_recall"] = 0.0
            result["answer_relevancy"] = (await relevancy.ascore(
                user_input=q, response=a)).value
            print(q, {n: round(result[n], 2) for n in names if n in result})
        results.append(result)

    with open("ragas_results.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, ["question", "lang", "type", "route", *names, "response"])
        writer.writeheader()
        writer.writerows(results)

    print("\nŚrednie:")
    for lang in ("en", "pl"):
        for n in names:
            values = [r[n] for r in results if n in r and r["lang"] == lang]
            if values:
                print(f"  {lang} {n}: {sum(values) / len(values):.3f} (n={len(values)})")
    print("\nDo ręcznej oceny:")
    for r in results:
        if r["type"] != "answerable":
            print(f"- [{r['type']}] {r['question']}\n  -> {r['response']}")


if __name__ == "__main__":
    if "--score" not in sys.argv:
        collect()
    asyncio.run(score())