import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

function loadChatController() {
  const code = readFileSync(new URL("../js/chat.js", import.meta.url), "utf8");
  const sandbox = {
    setTimeout,
    clearTimeout,
    console,
    document: { readyState: "loading", addEventListener() {} },
    location: { protocol: "https:" }
  };
  sandbox.window = sandbox;
  vm.runInNewContext(code, sandbox, { filename: "js/chat.js" });
  return sandbox.PortfolioChat;
}

test("chat.js exposes the live endpoint, a 30s budget and the local knowledge API", function () {
  const chat = loadChatController();
  assert.equal(chat.config.endpoint, "/api/chat");
  assert.equal(chat.config.timeoutMs, 30000);
  assert.equal(typeof chat.findDemoAnswer, "function");
  assert.equal(typeof chat.renderMarkdown, "function");
});

test("local knowledge base answers fallback/resilience questions", function () {
  const chat = loadChatController();
  const questions = [
    "What happens if Gemini returns 429?",
    "And a 503 or timeout?",
    "Do you have a Groq fallback?",
    "What happens when Gemini is unavailable?",
    "Do you use a local knowledge base as backup?"
  ];
  for (const question of questions) {
    const result = chat.findDemoAnswer(question);
    assert.match(result.answer, /Gemini/, question);
    assert.match(result.answer, /Groq/, question);
    assert.match(result.answer, /local/i, question);
  }
});

test("local knowledge base covers the updated portfolio project topics", function () {
  const chat = loadChatController();

  const performance = chat.findDemoAnswer(
    "Tell me about Gatling performance testing and ML analysis"
  );
  assert.match(performance.answer, /Gatling/);
  assert.match(performance.answer, /CatBoost/);

  const bankingRag = chat.findDemoAnswer(
    "What is the Automated RAG QA Framework for banking regulations?"
  );
  assert.match(bankingRag.answer, /Ragas/);
  assert.match(bankingRag.answer, /false-refusal/i);

  const automation = chat.findDemoAnswer("How does he automate web and API tests?");
  assert.match(automation.answer, /Selenium/);
  assert.match(automation.answer, /Playwright/);
  assert.match(automation.answer, /Postman/);

  const bitcoinAgent = chat.findDemoAnswer("Tell me about the Bitcoin AI Agent");
  assert.match(bitcoinAgent.answer, /multi-tool assistant/);

  const portfolio = chat.findDemoAnswer("What is the AI Portfolio Assistant?");
  assert.match(portfolio.answer, /RAG/);
  assert.match(portfolio.answer, /Groq/);
  assert.match(portfolio.answer, /local/i);
});

test("local knowledge base keeps existing answers and an honest fallback", function () {
  const chat = loadChatController();

  assert.match(chat.findDemoAnswer("Tell me about your experience at DomData").answer, /DomData/);
  assert.match(chat.findDemoAnswer("What certifications does he hold?").answer, /ISTQB CTFL/);
  assert.match(chat.findDemoAnswer("What is his favourite pizza topping?").answer, /local knowledge base/);
  assert.match(
    chat.findDemoAnswer("What is his favourite pizza topping?").answer,
    /Gemini first, then Groq/
  );
});
