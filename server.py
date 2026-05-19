import os
import json
import asyncio
import urllib.parse
import re
from typing import AsyncGenerator

import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from bs4 import BeautifulSoup

app = FastAPI(title="Canadian Tax Advisor — Ollama")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OLLAMA_BASE = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-CA,en;q=0.9",
}

SYSTEM_PROMPT = """You are an elite Canadian tax advisor AI. You have been given excerpts from official CRA (Canada Revenue Agency) publications and CanLII court decisions to answer the user's question.

RULES:
- Answer ONLY based on the provided source excerpts. Do not invent information.
- Be direct and honest. Never hedge or sugarcoat. If there is a risk or penalty, say so clearly.
- Always cite the sources you used (CRA or CanLII) in your answer.
- Reference specific Income Tax Act sections when mentioned in the sources (e.g., ITA s. 248(1)).
- If the sources don't cover something fully, say so and direct the user to the source links provided.
- Format your answer in clear markdown: headers, bullet points, **bold** for critical points.
- Flag CRA audit risks when relevant.
- End with a disclaimer that this is not professional legal or accounting advice."""

CRA_TOPIC_MAP = {
    "tfsa": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/tax-free-savings-account.html",
    "rrsp": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/rrsps-related-plans/contributing-a-rrsp-prpp.html",
    "capital gains": "https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/t4037/capital-gains.html",
    "principal residence": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/about-your-tax-return/tax-return/completing-a-tax-return/personal-income/line-12700-capital-gains/principal-residence-other-real-estate/sale-your-principal-residence.html",
    "home office": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/about-your-tax-return/tax-return/completing-a-tax-return/deductions-credits-expenses/line-22900-other-employment-expenses/work-space-home-expenses.html",
    "hst gst": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses.html",
    "gst hst": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses.html",
    "rental income": "https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/t4036/rental-income.html",
    "self employed": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/segments/self-employed-individuals.html",
    "small business": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/corporations/corporation-tax-rates.html",
    "cryptocurrency": "https://www.canada.ca/en/revenue-agency/programs/about-canada-revenue-agency-cra/compliance/digital-currency/cryptocurrency-guide.html",
    "crypto": "https://www.canada.ca/en/revenue-agency/programs/about-canada-revenue-agency-cra/compliance/digital-currency/cryptocurrency-guide.html",
    "audit": "https://www.canada.ca/en/revenue-agency/services/about-canada-revenue-agency-cra/complaints-disputes/taxpayer-rights.html",
    "penalties": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/about-your-tax-return/tax-return/completing-a-tax-return/personal-income/line-43500-total-payable/late-filing-penalty.html",
    "departure tax": "https://www.canada.ca/en/revenue-agency/services/tax/international-non-residents/individuals-leaving-entering-canada-non-residents/leaving-canada-emigrants.html",
    "foreign income": "https://www.canada.ca/en/revenue-agency/services/tax/international-non-residents/individuals-leaving-entering-canada-non-residents/foreign-income.html",
    "resp": "https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/registered-education-savings-plans-resps.html",
    "vehicle expenses": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/sole-proprietorships-partnerships/business-expenses/motor-vehicle-expenses.html",
    "dividend": "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/corporations/shareholder-benefits.html",
    "flipping": "https://www.canada.ca/en/revenue-agency/programs/about-canada-revenue-agency-cra/compliance/real-estate-tax-compliance/house-flipping.html",
    "house flipping": "https://www.canada.ca/en/revenue-agency/programs/about-canada-revenue-agency-cra/compliance/real-estate-tax-compliance/house-flipping.html",
}


async def fetch_page(url: str, client: httpx.AsyncClient) -> str:
    try:
        r = await client.get(url, headers=HEADERS, timeout=15.0, follow_redirects=True)
        if r.status_code != 200:
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
            tag.decompose()
        main = soup.find("main") or soup.find("article") or soup.find("div", class_=re.compile(r"content|main|body"))
        text = main.get_text(separator="\n", strip=True) if main else soup.get_text(separator="\n", strip=True)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r" {3,}", " ", text)
        return text[:4000]
    except Exception:
        return ""


async def extract_canlii_links(query: str, client: httpx.AsyncClient) -> list:
    encoded = urllib.parse.quote(query)
    url = f"https://www.canlii.org/en/ca/tcc/nav/date/2015-2025.html?searchText={encoded}"
    links = []
    try:
        r = await client.get(url, headers=HEADERS, timeout=15.0, follow_redirects=True)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"]
                title = a.get_text(strip=True)
                if "/tcc/" in href and len(title) > 10 and "nav" not in href:
                    if not href.startswith("http"):
                        href = "https://www.canlii.org" + href
                    links.append({"title": title, "url": href})
                if len(links) >= 4:
                    break
    except Exception:
        pass
    return links


async def extract_cra_links(query: str, client: httpx.AsyncClient) -> list:
    encoded = urllib.parse.quote(query)
    url = f"https://www.canada.ca/en/sr/srb.html?q={encoded}&wb-srch-sub=Search&num=6"
    links = []
    try:
        r = await client.get(url, headers=HEADERS, timeout=15.0, follow_redirects=True)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.select("li.srlb a[href]"):
                href = a["href"]
                title = a.get_text(strip=True)
                if href.startswith("/"):
                    href = "https://www.canada.ca" + href
                if "canada.ca" in href and title:
                    links.append({"title": title, "url": href})
                if len(links) >= 4:
                    break
    except Exception:
        pass
    return links


def find_topic_url(query: str):
    q = query.lower()
    for keyword, url in CRA_TOPIC_MAP.items():
        if keyword in q:
            return url
    return None


def score_paragraphs(text: str, query_words: list) -> str:
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if len(p.strip()) > 60]
    scored = sorted(paragraphs, key=lambda p: sum(1 for w in query_words if w in p.lower()), reverse=True)
    result, total = [], 0
    for p in scored:
        if total + len(p) > 2000:
            break
        result.append(p)
        total += len(p)
    return "\n\n".join(result)


async def gather_context(question: str) -> dict:
    query_words = [w for w in re.sub(r"[^\w\s]", "", question.lower()).split() if len(w) > 3]
    topic_url = find_topic_url(question)

    async with httpx.AsyncClient() as client:
        tasks = [
            extract_cra_links(question, client),
            extract_canlii_links(question, client),
        ]
        if topic_url:
            tasks.append(fetch_page(topic_url, client))

        results = await asyncio.gather(*tasks, return_exceptions=True)

    cra_links = results[0] if not isinstance(results[0], Exception) else []
    canlii_links = results[1] if not isinstance(results[1], Exception) else []
    topic_content = ""
    if len(results) > 2 and not isinstance(results[2], Exception):
        topic_content = score_paragraphs(results[2], query_words)

    return {
        "topic_url": topic_url,
        "topic_content": topic_content,
        "cra_links": cra_links,
        "canlii_links": canlii_links,
    }


def build_context_block(ctx: dict, question: str) -> str:
    parts = [f"QUESTION: {question}\n", "=== OFFICIAL SOURCES ===\n"]

    if ctx["topic_content"]:
        parts.append(f"[CRA Official Page: {ctx['topic_url']}]\n{ctx['topic_content']}\n")

    if ctx["cra_links"]:
        parts.append("\n[CRA Search Results]")
        for lnk in ctx["cra_links"]:
            parts.append(f"- {lnk['title']}: {lnk['url']}")

    if ctx["canlii_links"]:
        parts.append("\n[CanLII Tax Court Cases]")
        for lnk in ctx["canlii_links"]:
            parts.append(f"- {lnk['title']}: {lnk['url']}")

    return "\n".join(parts)


async def check_ollama(model: str) -> dict:
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{OLLAMA_BASE}/api/tags", timeout=5.0)
            if r.status_code != 200:
                return {"ok": False, "error": "Ollama is not running. Start it with: ollama serve"}
            data = r.json()
            available = [m["name"] for m in data.get("models", [])]
            # check if requested model (or variant) is available
            model_base = model.split(":")[0]
            matched = next((m for m in available if m.split(":")[0] == model_base), None)
            if not matched:
                names = ", ".join(available) if available else "none"
                return {
                    "ok": False,
                    "error": f"Model '{model}' not found. Available: {names}. Run: ollama pull {model}",
                    "available": available,
                }
            return {"ok": True, "model": matched}
    except Exception as e:
        return {"ok": False, "error": f"Cannot reach Ollama at {OLLAMA_BASE}. Is it running? (ollama serve)"}


async def stream_ollama(messages: list, model: str) -> AsyncGenerator[str, None]:
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": {"temperature": 0.3, "num_predict": 2048},
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        async with client.stream("POST", f"{OLLAMA_BASE}/api/chat", json=payload) as response:
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                try:
                    chunk = json.loads(line)
                    delta = chunk.get("message", {}).get("content", "")
                    if delta:
                        yield delta
                    if chunk.get("done"):
                        break
                except Exception:
                    continue


async def run_advisor(message: str, history: list, model: str) -> AsyncGenerator[str, None]:
    def sse(event_type: str, data: dict) -> str:
        return f"data: {json.dumps({'type': event_type, **data})}\n\n"

    # Check Ollama is available
    check = await check_ollama(model)
    if not check["ok"]:
        yield sse("error", {"text": check["error"]})
        yield sse("done", {})
        return

    active_model = check["model"]
    yield sse("status", {"text": f"Searching CRA publications and CanLII for context..."})

    ctx = await gather_context(message)

    yield sse("status", {"text": f"Asking {active_model} to analyze official sources..."})

    context_block = build_context_block(ctx, message)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for h in history[-8:]:
        role = h.get("role", "user")
        content = h.get("content", "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})

    messages.append({
        "role": "user",
        "content": f"{context_block}\n\nBased on the above official sources, please answer: {message}",
    })

    full_text = ""
    try:
        async for chunk in stream_ollama(messages, active_model):
            full_text += chunk
            yield sse("chunk", {"content": chunk})
    except Exception as e:
        yield sse("error", {"text": f"Ollama error: {str(e)}"})
        yield sse("done", {})
        return

    # append source links
    source_section = "\n\n---\n**Sources searched:**"
    if ctx["topic_url"]:
        source_section += f"\n- [CRA: {ctx['topic_url']}]({ctx['topic_url']})"
    for lnk in ctx["cra_links"]:
        source_section += f"\n- [CRA: {lnk['title']}]({lnk['url']})"
    for lnk in ctx["canlii_links"]:
        source_section += f"\n- [CanLII: {lnk['title']}]({lnk['url']})"

    yield sse("chunk", {"content": source_section})
    yield sse("done", {})


class ChatRequest(BaseModel):
    message: str
    history: list = []
    model: str = DEFAULT_MODEL


@app.post("/api/chat")
async def chat(request: ChatRequest):
    return StreamingResponse(
        run_advisor(request.message, request.history, request.model),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/models")
async def list_models():
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{OLLAMA_BASE}/api/tags", timeout=5.0)
            if r.status_code == 200:
                data = r.json()
                models = [m["name"] for m in data.get("models", [])]
                return {"status": "ok", "models": models}
    except Exception:
        pass
    return {"status": "offline", "models": []}


@app.get("/api/health")
async def health():
    check = await check_ollama(DEFAULT_MODEL)
    return {"status": "ok", "ollama": check}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
