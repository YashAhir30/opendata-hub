"""
AI Data Assistant agent for OpenData Hub.

Implements tool/function calling in the spirit of Anthropic's "Building Effective
Agents": the model returns a request to call a tool with arguments, THIS code runs
the real backend function (see agent_tools.py), feeds the result back, and loops
until a final answer.

Two execution strategies share the SAME tools:
  * LLM path  - AI_PROVIDER in {gemini, openai} with AI_API_KEY set. Real
                function calling; the model orchestrates multiple tools.
  * Heuristic - no key configured. A deterministic intent router that still
                invokes the real tools, so the assistant stays functional.

Returns a structured result the chat UI renders: a text reply, the ordered steps
(tool calls) taken, and typed artifacts (chart data, export link, ingest options,
result table, dataset list).
"""
import json
import re
import inspect
from typing import Dict, Any, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.database.session import settings
from app.models.user import User
from app.models.dataset import DatasetColumn
from app.services import agent_tools as T
from app.services.agent_tools import ToolError

MAX_STEPS = 8

# --------------------------------------------------------------------------- #
# Tool registry: schema (for the LLM) + handler (the real function)
# --------------------------------------------------------------------------- #
TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_public_datasets",
        "description": "Search approved public data sources (World Bank, WHO, UCI ML Repository, Hugging Face, Wikipedia tables, Data.gov.in, NASA) for datasets matching a topic. Use when the user wants public data the open dataset does not have.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Concise topic keywords to search for, e.g. 'population of India', 'malaria', 'heart disease'"}
        }, "required": ["query"]},
        "handler": T.search_public_datasets,
    },
    # NOTE: importing is intentionally NOT an agent tool. The assistant presents
    # search results as "Collect & Ingest" cards and the USER clicks to import,
    # so the AI never imports datasets on its own.
    {
        "name": "list_my_datasets",
        "description": "List datasets the user can analyze (their uploads plus public ones).",
        "parameters": {"type": "object", "properties": {}},
        "handler": T.list_my_datasets,
    },
    {
        "name": "get_dataset_summary",
        "description": "Summarize a stored dataset: size, data-quality score, column types, and generated insights.",
        "parameters": {"type": "object", "properties": {
            "dataset_id": {"type": "integer"}
        }, "required": ["dataset_id"]},
        "handler": T.get_dataset_summary,
    },
    {
        "name": "query_dataset",
        "description": "Answer a specific analytical question about a stored dataset using read-only SQL (totals, averages, top/bottom, group-by, trends).",
        "parameters": {"type": "object", "properties": {
            "dataset_id": {"type": "integer"},
            "question": {"type": "string"},
        }, "required": ["dataset_id", "question"]},
        "handler": T.query_dataset,
    },
    {
        "name": "create_chart",
        "description": "Generate chart data (labels + values) from a stored dataset. chart_type one of bar,line,pie,scatter,histogram.",
        "parameters": {"type": "object", "properties": {
            "dataset_id": {"type": "integer"},
            "chart_type": {"type": "string"},
            "x_column": {"type": "string"},
            "y_column": {"type": "string"},
            "aggregation": {"type": "string", "description": "SUM, AVG, MIN, MAX, COUNT or omit"},
        }, "required": ["dataset_id", "chart_type", "x_column"]},
        "handler": T.create_chart,
    },
    {
        "name": "export_dataset",
        "description": "Export a dataset/report. format one of excel, pdf, zip. Returns a download URL.",
        "parameters": {"type": "object", "properties": {
            "dataset_id": {"type": "integer"},
            "format": {"type": "string"},
        }, "required": ["dataset_id", "format"]},
        "handler": T.export_dataset,
    },
]
TOOL_BY_NAME = {t["name"]: t for t in TOOLS}


async def _dispatch(name: str, args: Dict[str, Any], db: Session, user: User,
                    context_dataset_id: Optional[int]) -> Dict[str, Any]:
    spec = TOOL_BY_NAME.get(name)
    if not spec:
        raise ToolError(f"Unknown tool '{name}'.")
    args = dict(args or {})
    # inject current-dataset context when the model omits it
    if "dataset_id" in spec["parameters"].get("properties", {}) and not args.get("dataset_id"):
        if context_dataset_id:
            args["dataset_id"] = context_dataset_id
        else:
            raise ToolError("No dataset selected. Open a dataset or say which one by id/name.")
    handler = spec["handler"]
    # validate/resolve dataset_id against permissions up front where relevant
    if isinstance(args.get("dataset_id"), (int, str)):
        ds = T.resolve_dataset(db, user, args["dataset_id"])
        args["dataset_id"] = ds.id
    result = handler(db, user, **args)
    if inspect.iscoroutine(result):
        result = await result
    return result


def _artifact_for(name: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """Map a tool result into a typed artifact the frontend can render."""
    if name == "search_public_datasets":
        return {"type": "ingest_options", "options": result.get("results", [])}
    if name == "create_chart":
        return {"type": "chart", "chart": result}
    if name == "export_dataset":
        return {"type": "export", "export": result}
    if name == "query_dataset" and result.get("rows"):
        return {"type": "table", "columns": result.get("columns"), "rows": result.get("rows")}
    if name == "list_my_datasets":
        return {"type": "datasets", "datasets": result.get("datasets", [])}
    if name == "get_dataset_summary":
        return {"type": "summary", "summary": result}
    if name == "import_public_dataset":
        return {"type": "import", "import": result}
    return {}


# --------------------------------------------------------------------------- #
# Public entrypoint
# --------------------------------------------------------------------------- #
async def run_agent(db: Session, user: User, question: str,
                    history: Optional[List[Dict[str, str]]] = None,
                    context_dataset_id: Optional[int] = None) -> Dict[str, Any]:
    provider = (settings.AI_PROVIDER or "mock").lower()
    use_llm = provider in ("gemini", "openai") and bool(settings.AI_API_KEY)
    if use_llm:
        try:
            return await _run_llm(db, user, question, history or [], context_dataset_id, provider)
        except Exception as e:
            # Never hard-fail the chat: fall back to the deterministic router.
            print(f"[agent] LLM path failed ({e}); using heuristic fallback.")
    return await _run_heuristic(db, user, question, context_dataset_id)


# --------------------------------------------------------------------------- #
# LLM path (real function calling)
# --------------------------------------------------------------------------- #
SYSTEM_PROMPT = (
    "You are the OpenData Hub data assistant. You help users analyze data by calling "
    "tools. Follow these rules strictly:\n"
    "1. Be decisive and efficient. Use the FEWEST tool calls needed, then give a clear "
    "final text answer. Do NOT repeat the same tool with identical arguments.\n"
    "2. If a dataset is open, answer the user's question from it using query_dataset / "
    "create_chart / get_dataset_summary.\n"
    "3. If NO dataset is open and the user asks an analytical question (e.g. about sales, "
    "population, etc.), call list_my_datasets first to see if a matching dataset is already "
    "stored and query it; otherwise call search_public_datasets.\n"
    "4. If the user asks to find public datasets or asks for data the open dataset does NOT "
    "contain, call search_public_datasets with concise topic keywords and present the results — "
    "do NOT import anything. The user imports by clicking a result; you never import.\n"
    "5. Never fabricate data. Base every number on a tool result.\n"
    "6. Always finish with a short, direct answer to what the user asked. If part of the "
    "request can't be answered from the open dataset, say so briefly and point to the "
    "search results.\n"
    "7. If a tool reports you do not have permission for a dataset, tell the user plainly "
    "that they don't have access — do NOT answer using a different dataset instead."
)


async def _run_llm(db, user, question, history, context_dataset_id, provider) -> Dict[str, Any]:
    steps: List[Dict[str, Any]] = []
    artifacts: List[Dict[str, Any]] = []
    if provider == "gemini":
        reply = await _gemini_loop(db, user, question, history, context_dataset_id, steps, artifacts)
    else:
        reply = await _openai_loop(db, user, question, history, context_dataset_id, steps, artifacts)
    return {"reply": reply, "provider": provider, "steps": steps, "artifacts": artifacts}


def _gemini_tools():
    return [{"function_declarations": [
        {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
        for t in TOOLS
    ]}]


async def _gemini_loop(db, user, question, history, context_dataset_id, steps, artifacts) -> str:
    ctx = f"\n(Currently open dataset_id: {context_dataset_id})" if context_dataset_id else ""
    contents = []
    for h in history[-6:]:
        role = "user" if h.get("role") == "user" else "model"
        contents.append({"role": role, "parts": [{"text": h.get("text", "")}]})
    contents.append({"role": "user", "parts": [{"text": question + ctx}]})

    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{settings.AI_MODEL}:generateContent?key={settings.AI_API_KEY}")
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "tools": _gemini_tools(),
        "contents": contents,
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        for step in range(MAX_STEPS):
            # On the final allowed step, drop tools so the model MUST produce a
            # text answer instead of looping into "didn't reach a final answer".
            if step == MAX_STEPS - 1:
                body.pop("tools", None)
            r = await client.post(url, json=body)
            r.raise_for_status()
            model_content = r.json()["candidates"][0]["content"]
            parts = model_content.get("parts", [])
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                return "".join(p.get("text", "") for p in parts).strip() or "Done."
            # Echo the model turn back VERBATIM so Gemini's required thoughtSignature
            # (a sibling of functionCall) is preserved — newer models 400 without it.
            contents.append(model_content)
            resp_parts = []
            for c in calls:
                name, args = c["name"], c.get("args", {}) or {}
                try:
                    result = await _dispatch(name, args, db, user, context_dataset_id)
                    steps.append({"tool": name, "args": args, "ok": True})
                    art = _artifact_for(name, result)
                    if art:
                        artifacts.append(art)
                except ToolError as e:
                    result = {"error": str(e)}
                    steps.append({"tool": name, "args": args, "ok": False, "error": str(e)})
                resp_parts.append({"functionResponse": {"name": name, "response": _trim(result)}})
            contents.append({"role": "user", "parts": resp_parts})
            body["contents"] = contents
    return "I took several steps but didn't reach a final answer — please refine your request."


async def _openai_loop(db, user, question, history, context_dataset_id, steps, artifacts) -> str:
    sys_extra = f"\nCurrently open dataset_id: {context_dataset_id}" if context_dataset_id else ""
    msgs = [{"role": "system", "content": SYSTEM_PROMPT + sys_extra}]
    for h in history[-6:]:
        msgs.append({"role": "user" if h.get("role") == "user" else "assistant",
                     "content": h.get("text", "")})
    msgs.append({"role": "user", "content": question})
    tools = [{"type": "function", "function": {
        "name": t["name"], "description": t["description"], "parameters": t["parameters"]}} for t in TOOLS]
    url = "https://api.openai.com/v1/chat/completions"
    headers = {"Authorization": f"Bearer {settings.AI_API_KEY}"}
    async with httpx.AsyncClient(timeout=30.0) as client:
        for step in range(MAX_STEPS):
            payload = {"model": "gpt-4o-mini", "messages": msgs}
            if step < MAX_STEPS - 1:  # drop tools on final step to force a text answer
                payload["tools"] = tools
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            m = r.json()["choices"][0]["message"]
            tcalls = m.get("tool_calls")
            if not tcalls:
                return (m.get("content") or "Done.").strip()
            msgs.append(m)
            for tc in tcalls:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    args = {}
                try:
                    result = await _dispatch(name, args, db, user, context_dataset_id)
                    steps.append({"tool": name, "args": args, "ok": True})
                    art = _artifact_for(name, result)
                    if art:
                        artifacts.append(art)
                except ToolError as e:
                    result = {"error": str(e)}
                    steps.append({"tool": name, "args": args, "ok": False, "error": str(e)})
                msgs.append({"role": "tool", "tool_call_id": tc["id"],
                             "content": json.dumps(_trim(result))})
    return "I took several steps but didn't reach a final answer — please refine your request."


def _trim(result: Dict[str, Any]) -> Dict[str, Any]:
    """Keep tool payloads small for the LLM context (drop big row/label arrays)."""
    r = dict(result)
    if isinstance(r.get("rows"), list):
        r["rows"] = r["rows"][:10]
    for k in ("labels", "values"):
        if isinstance(r.get(k), list) and len(r[k]) > 20:
            r[k] = r[k][:20] + ["…"]
    return r


# --------------------------------------------------------------------------- #
# Heuristic path (deterministic router — works with no API key)
# --------------------------------------------------------------------------- #
def _pick_chart_columns(cols: List[DatasetColumn], ctype: str, question: str = ""):
    q = (question or "").lower()

    def mentioned(c):
        return (c.original_column_name.lower() in q or c.column_name.lower() in q
                or c.column_name.replace("_", " ") in q)

    nums = [c for c in cols if c.data_type == "NUMERIC"]
    cats = [c for c in cols if c.data_type == "CATEGORICAL"]
    dates = [c for c in cols if c.data_type == "DATETIME"]
    mnums = [c for c in nums if mentioned(c)]
    mcats = [c for c in cats if mentioned(c)]
    mdates = [c for c in dates if mentioned(c)]

    def temporal():
        return (mdates[0] if mdates else (dates[0] if dates else next(
            (c for c in nums if re.search(r"year|month|date|quarter",
             (c.column_name + c.original_column_name).lower())), None)))

    if ctype == "scatter":
        pick = (mnums + [n for n in nums if n not in mnums])
        if len(pick) >= 2:
            return pick[0].column_name, pick[1].column_name
    if ctype == "histogram":
        n = (mnums or nums)
        return (n[0].column_name if n else None), None
    if ctype == "line":
        t = temporal()
        meas = (mnums[0] if mnums else next((n for n in nums if n is not t), None))
        if t and meas:
            return t.column_name, meas.column_name
    # bar / pie / default: a category (preferred: mentioned) by a measure
    x = (mcats[0] if mcats else (mdates[0] if mdates else
         (cats[0] if cats else (dates[0] if dates else (cols[0] if cols else None)))))
    y = (mnums[0] if mnums else (nums[0] if nums else None))
    return (x.column_name if x else None), (y.column_name if y else None)


async def _run_heuristic(db, user, question, context_dataset_id) -> Dict[str, Any]:
    q = (question or "").lower()
    steps, artifacts = [], []

    def run(name, **args):
        return _dispatch(name, args, db, user, context_dataset_id)

    try:
        # 1. list datasets
        if re.search(r"\b(my|list|which|what)\b.*\bdatasets?\b", q) or "my workspaces" in q:
            res = await run("list_my_datasets")
            steps.append({"tool": "list_my_datasets", "ok": True})
            artifacts.append(_artifact_for("list_my_datasets", res))
            n = len(res["datasets"])
            return _wrap(f"You have {n} dataset(s) available." if n else
                         "You don't have any datasets yet — upload one or search public sources.",
                         steps, artifacts)

        # 2. export
        if re.search(r"\b(export|download)\b", q) and context_dataset_id:
            fmt = "pdf" if "pdf" in q else ("zip" if "zip" in q else "excel")
            res = await run("export_dataset", format=fmt)
            steps.append({"tool": "export_dataset", "ok": True})
            artifacts.append(_artifact_for("export_dataset", res))
            return _wrap(f"Your {res['format']} export is ready to download.", steps, artifacts)

        # 3. chart / visualize
        if re.search(r"(chart|graph|plot|visuali|\bbar\b|\bline\b|\bpie\b|scatter|histogram|trend|distribution)", q) and context_dataset_id:
            ctype = next((t for t in ["line", "pie", "scatter", "histogram", "bar"] if t in q), None)
            if not ctype:
                ctype = "line" if "trend" in q else ("histogram" if "distribution" in q else "bar")
            cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == context_dataset_id).all()
            xcol, ycol = _pick_chart_columns(cols, ctype, question)
            if not xcol:
                return _wrap("I couldn't find suitable columns to chart.", steps, artifacts)
            res = await run("create_chart", chart_type=ctype, x_column=xcol, y_column=ycol)
            steps.append({"tool": "create_chart", "ok": True})
            artifacts.append(_artifact_for("create_chart", res))
            return _wrap(f"Here is a {ctype} chart of {res.get('y_column') or 'counts'} by {res['x_column']}.",
                         steps, artifacts)

        # 4. summary / insights
        if re.search(r"(summar|insight|overview|describe|tell me about|data quality|quality score)", q) and context_dataset_id:
            res = await run("get_dataset_summary")
            steps.append({"tool": "get_dataset_summary", "ok": True})
            artifacts.append(_artifact_for("get_dataset_summary", res))
            return _wrap(
                f"**{res['name']}** — {res['rows']} rows, {res['columns']} columns, "
                f"quality {res['quality_score']}/100.", steps, artifacts)

        # 5. explicit external-data search intent
        search_kw = ["population of", "gdp of", "data of", "data for", "data about", "data on",
                     "find data", "find dataset", "find public", "search for", "fetch", "ingest",
                     "collect", "download data", "public data", "public dataset",
                     "from world bank", "from kaggle", "from who", "from uci", "statistics of"]
        wants_external = any(k in q for k in search_kw)

        if context_dataset_id and not wants_external:
            # 6. answer from the open dataset
            res = await run("query_dataset", question=question)
            steps.append({"tool": "query_dataset", "ok": True})
            if res.get("answerable"):
                artifacts.append(_artifact_for("query_dataset", res))
                return _wrap(_summarize_rows(question, res), steps, artifacts)
            # fall through to search if the dataset can't answer

        if not context_dataset_id and not wants_external:
            # 6b. Check if an already-stored dataset matches the question before searching online
            listed = await run("list_my_datasets")
            q_words = set(re.findall(r"[a-z0-9]{3,}", q))
            best_ds = None
            best_score = 0
            for ds in listed.get("datasets", []):
                if ds.get("status") != "SUCCESS":
                    continue
                ds_words = set(re.findall(r"[a-z0-9]{3,}", (ds.get("name") or "").lower()))
                cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == ds["id"]).all()
                for c in cols:
                    ds_words.update(re.findall(r"[a-z0-9]{3,}", c.column_name.lower()))
                    ds_words.update(re.findall(r"[a-z0-9]{3,}", (c.original_column_name or "").lower()))
                overlap = len(q_words & ds_words)
                if overlap > best_score:
                    best_score = overlap
                    best_ds = ds
            if best_ds and best_score >= 1:
                res = await _dispatch("query_dataset", {"dataset_id": best_ds["id"], "question": question},
                                      db, user, best_ds["id"])
                steps.append({"tool": "query_dataset", "args": {"dataset_id": best_ds["id"]}, "ok": True})
                if res.get("answerable"):
                    artifacts.append(_artifact_for("query_dataset", res))
                    return _wrap(
                        f"From **{best_ds['name']}**:\n{_summarize_rows(question, res)}",
                        steps, artifacts,
                    )

        # 7. search public sources
        res = await run("search_public_datasets", query=question)
        steps.append({"tool": "search_public_datasets", "ok": True})
        if res["results"]:
            artifacts.append(_artifact_for("search_public_datasets", res))
            return _wrap(
                f"I found {res['count']} dataset(s) from trusted sources for \"{question}\". "
                "Click Collect on any to import it, then you can analyze, chart and export it.",
                steps, artifacts)
        return _wrap(
            "I couldn't find that in the open dataset or in public sources. "
            "Try rephrasing, or upload your own file in Ingest & Upload.", steps, artifacts)

    except ToolError as e:
        return _wrap(f"⚠️ {e}", steps, artifacts)
    except Exception as e:
        return _wrap(f"⚠️ Something went wrong: {e}", steps, artifacts)


def _summarize_rows(question: str, res: Dict[str, Any]) -> str:
    rows = res.get("rows", [])
    if not rows:
        return "No matching records were found."
    sample = rows[0]
    if "count" in sample and len(sample) == 1:
        return f"The result is **{list(sample.values())[0]}**."
    if "value" in sample and len(sample) == 2:
        label_key = [k for k in sample if k != "value"][0]
        lines = [f"- **{r[label_key]}**: {r['value']:,}" if isinstance(r['value'], (int, float))
                 else f"- **{r[label_key]}**: {r['value']}" for r in rows[:8]]
        more = f"\n(+{len(rows)-8} more)" if len(rows) > 8 else ""
        return f"Here is {question}:\n" + "\n".join(lines) + more
    return f"Returned {res['row_count']} row(s). See the table below."


def _wrap(reply, steps, artifacts):
    return {"reply": reply, "provider": "heuristic", "steps": steps, "artifacts": artifacts}


# --------------------------------------------------------------------------- #
# Multi-dataset comparison
# --------------------------------------------------------------------------- #
async def _llm_text(prompt: str) -> Optional[str]:
    """One-shot text generation via the configured provider (no tools). None on failure."""
    provider = (settings.AI_PROVIDER or "mock").lower()
    if not (provider in ("gemini", "openai") and settings.AI_API_KEY):
        return None
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            if provider == "gemini":
                url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                       f"{settings.AI_MODEL}:generateContent?key={settings.AI_API_KEY}")
                r = await client.post(url, json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]})
                r.raise_for_status()
                return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip()
            else:
                r = await client.post("https://api.openai.com/v1/chat/completions",
                                      headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
                                      json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}]})
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"[compare] LLM summary failed: {e}")
        return None


def _heuristic_compare_summary(profiles) -> str:
    with_metric = [p for p in profiles if p.get("metric", {}).get("avg") is not None]
    lines = [f"Comparing **{len(profiles)} datasets**:"]
    biggest = max(profiles, key=lambda p: p["rows"])
    lines.append(f"- Largest by rows: **{biggest['name']}** ({biggest['rows']:,} rows).")
    if with_metric:
        top = max(with_metric, key=lambda p: p["metric"]["avg"])
        lines.append(f"- Highest average {top['metric']['metric']}: **{top['name']}** "
                     f"(avg {top['metric']['avg']:,.2f}).")
    return "\n".join(lines)


async def run_compare(db, user, dataset_ids) -> Dict[str, Any]:
    data = T.compare_datasets(db, user, dataset_ids)
    profiles = data["profiles"]

    # Build a concise, grounded comparison summary (LLM if available, else heuristic)
    facts = "\n".join(
        f"- {p['name']}: {p['rows']} rows, {p['columns']} cols, quality {p['quality_score']}/100"
        + (f", {p['metric']['metric']} avg={p['metric']['avg']}, min={p['metric']['min']}, max={p['metric']['max']}"
           if p.get("metric", {}).get("avg") is not None else "")
        for p in profiles)
    prompt = ("Compare these datasets for a data analyst in 3-5 short bullet points. "
              "Be specific and use the numbers. Do not invent data.\n\n" + facts)
    reply = await _llm_text(prompt) or _heuristic_compare_summary(profiles)

    return {
        "reply": reply,
        "provider": (settings.AI_PROVIDER if settings.AI_API_KEY else "heuristic"),
        "steps": [{"tool": "compare_datasets", "ok": True}],
        "artifacts": [{"type": "comparison", "profiles": profiles, "chart": data["chart"]}],
    }
