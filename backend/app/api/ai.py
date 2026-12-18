from datetime import datetime, date
from decimal import Decimal
from typing import Dict, Any, List, Optional
from urllib.parse import urlencode
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.database.session import get_db, engine
from app.models.user import User
from app.models.dataset import Dataset, DatasetColumn
from app.models.query import QueryHistory, AIResponse, Insight
from app.schemas.query import AIQueryRequest, AIQueryResponse, InsightResponse
from app.security.auth import get_current_user
from app.services.ai import AIService
from app.api.analytics import check_dataset_access

router = APIRouter(prefix="/api/ai", tags=["ai"])


def _json_safe(value: Any) -> Any:
    """Convert database-native types into JSON-serializable Python values."""
    if isinstance(value, Decimal):
        # Preserve integers as int, otherwise use float
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value

@router.post("/query", response_model=AIQueryResponse)
async def ask_dataset_question(
    payload: AIQueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    dataset_id = payload.dataset_id
    question = payload.question

    # 1. Access validation
    dataset = check_dataset_access(dataset_id, db, current_user)

    # Helper: search all trusted public sources and return an ingest-suggestion
    # response, or None if nothing relevant was found online. This lets the user
    # pull ANY data from verified sources (World Bank, WHO, NASA, NOAA, data.gov,
    # Kaggle, Hugging Face, ...) directly from the chat, then Collect -> visualize
    # -> export it. It is used in two situations:
    #   (a) the user explicitly asks to fetch/find external data, or
    #   (b) the current dataset genuinely cannot answer the question.
    async def _search_and_suggest():
        from app.services.search_aggregator import SearchAggregator
        search_results = await SearchAggregator.search(question)
        if not search_results:
            return None

        options_text = ""
        for sr in search_results[:5]:  # Show top 5 results
            encoded = urlencode({
                "source_type": sr.source_type,
                "dataset_name": sr.dataset_name,
                "indicator": sr.indicator,
                "description": (sr.description or "")[:120],
                "requires_key": str(sr.requires_key),
            })
            options_text += f"\n[INGEST_OPTION:{encoded}]"

        explanation = (
            "This dataset doesn't cover that, so I searched trusted public data sources "
            "and found the following. Click 'Collect & Ingest Now' on any option to import "
            "it as a new dataset — you can then visualize it in the Chart Visualizer and "
            "export it as CSV / PDF / ZIP.\n" + options_text
        )

        query_log = QueryHistory(
            user_id=current_user.id,
            dataset_id=dataset_id,
            natural_language_query=question,
            generated_query=None,
            execution_status="SUCCESS",
            result_summary=None
        )
        db.add(query_log)
        db.flush()

        ai_resp = AIResponse(
            query_id=query_log.id,
            response_text=explanation,
            response_metadata={"type": "ingest_suggestion"}
        )
        db.add(ai_resp)
        db.commit()

        return AIQueryResponse(
            query_id=query_log.id,
            natural_language_query=question,
            generated_query=None,
            execution_status="SUCCESS",
            result=None,
            explanation=explanation
        )

    # Detect EXPLICIT intent to pull NEW/external data. Topic phrases like
    # "population of india" or "gdp of brazil" are intentionally NOT short-circuited
    # here so that if the currently open dataset ALREADY contains that data, it
    # answers directly; otherwise generate_sql_query returns UNSUPPORTED and
    # _search_and_suggest() runs automatically.
    question_lower = question.lower()
    dataset_request_keywords = [
        "ingest", "fetch", "collect", "download", "import", "get data",
        "public data", "new data", "add data", "add dataset",
        "find a dataset", "find dataset", "find data", "search for", "look for",
        "another dataset", "external data", "from the internet", "on the internet",
        "online data", "from world bank", "from kaggle", "from who", "from nasa",
        "from noaa", "from data.gov", "from uci", "from hugging face", "from wikipedia",
    ]

    has_explicit_ingest_intent = any(kw in question_lower for kw in dataset_request_keywords)

    if has_explicit_ingest_intent:
        search_response = await _search_and_suggest()
        if search_response is not None:
            return search_response
        # If nothing was found online, fall through and try to answer from the dataset.

    # 2. Retrieve column definitions
    columns = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()
    if not columns:
        raise HTTPException(status_code=400, detail="Column definitions are missing for this dataset.")

    valid_cols = [c.column_name for c in columns]

    # 3. Ask AI to generate SQL
    sql_query = await AIService.generate_sql_query(dataset_id, question, columns)

    if sql_query == "UNSUPPORTED":
        # The current dataset can't answer -> automatically search verified online
        # sources so the user can pull the data instead of hitting a dead end.
        search_response = await _search_and_suggest()
        if search_response is not None:
            return search_response

        explanation = (
            "The selected dataset does not contain enough information to answer this question, "
            "and I couldn't find a matching dataset in the trusted public sources right now. "
            "Try rephrasing (e.g. 'population of India', 'GDP of Brazil') or use the "
            "'Ingest & Upload' tab in the sidebar."
        )
        query_log = QueryHistory(
            user_id=current_user.id,
            dataset_id=dataset_id,
            natural_language_query=question,
            generated_query=None,
            execution_status="FAILED",
            result_summary=None
        )
        db.add(query_log)
        db.flush()

        ai_resp = AIResponse(
            query_id=query_log.id,
            response_text=explanation,
            response_metadata={"type": "unsupported"}
        )
        db.add(ai_resp)
        db.commit()

        return AIQueryResponse(
            query_id=query_log.id,
            natural_language_query=question,
            generated_query=None,
            execution_status="FAILED",
            result=None,
            explanation=explanation
        )

    # 4. Security validation checks
    is_valid, err_msg = AIService.validate_sql_query(sql_query, dataset_id, valid_cols)

    # Save query execution metadata
    query_log = QueryHistory(
        user_id=current_user.id,
        dataset_id=dataset_id,
        natural_language_query=question,
        generated_query=sql_query,
        execution_status="SUCCESS" if is_valid else "FAILED",
        result_summary=None
    )
    db.add(query_log)
    db.flush()

    if not is_valid:
        # Save failed explanation
        db.commit()
        raise HTTPException(
            status_code=400,
            detail=f"The query generated by the AI was blocked by security filters: {err_msg}. SQL: {sql_query}"
        )

    # 5. Execute read-only SQL on dynamic database table (with 1-shot LLM repair on DB error)
    def _run_readonly(sql: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY;"))
            res = conn.execute(text(sql))
            headers = list(res.keys())
            for row in res:
                out.append({h: _json_safe(v) for h, v in zip(headers, row)})
        return out

    try:
        try:
            results = _run_readonly(sql_query)
        except Exception as first_err:
            repaired = await AIService.repair_sql_query(
                dataset_id, question, columns, sql_query, str(first_err)
            )
            if repaired:
                ok2, _ = AIService.validate_sql_query(repaired, dataset_id, valid_cols)
                if ok2:
                    sql_query = repaired
                    query_log.generated_query = sql_query
                    results = _run_readonly(sql_query)
                else:
                    raise first_err
            else:
                raise first_err

        # Update log summary
        query_log.result_summary = {"row_count": len(results), "sample": results[:3]}
        db.add(query_log)

    except Exception as e:
        query_log.execution_status = "FAILED"
        db.commit()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to execute generated SQL query: {str(e)}. Query was: {sql_query}"
        )

    # 6. Ask AI to explain SQL results
    explanation = await AIService.explain_query_results(question, sql_query, results, dataset.name)

    # 7. Save response
    ai_resp = AIResponse(
        query_id=query_log.id,
        response_text=explanation,
        response_metadata={"sql": sql_query}
    )
    db.add(ai_resp)
    db.commit()

    return AIQueryResponse(
        query_id=query_log.id,
        natural_language_query=question,
        generated_query=sql_query,
        execution_status="SUCCESS",
        result=results,
        explanation=explanation
    )

@router.post("/search")
async def search_public_data(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Dataset-agnostic data finder used by the standalone AI Assistant page.
    Searches every trusted public source for the user's request and returns
    structured ingest options (no existing dataset required).
    """
    question = (payload.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please enter what data you are looking for.")

    from app.services.search_aggregator import SearchAggregator
    results = await SearchAggregator.search(question)

    options = [{
        "source_type": sr.source_type,
        "dataset_name": sr.dataset_name,
        "indicator": sr.indicator,
        "description": (sr.description or "")[:160],
        "requires_key": sr.requires_key,
    } for sr in results[:8]]

    # Record the global search in the audit log (QueryHistory requires a dataset)
    from app.models.other import AuditLog
    db.add(AuditLog(
        user_id=current_user.id,
        action="AI_SEARCH",
        details=f"Global data search: '{question}' -> {len(options)} result(s)"
    ))
    db.commit()

    return {"success": True, "query": question, "results": options}


@router.get("/insights/{dataset_id}", response_model=List[InsightResponse])
def get_dataset_insights(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_dataset_access(dataset_id, db, current_user)
    insights = db.query(Insight).filter(Insight.dataset_id == dataset_id).all()
    return insights


class AgentRequest(BaseModel):
    question: str
    dataset_id: Optional[int] = None
    history: Optional[List[Dict[str, str]]] = None


@router.post("/agent")
async def agent_chat(
    payload: AgentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Unified AI Data Assistant: natural-language -> real tool calls (search,
    import, query, summarize, chart, export). Works dataset-bound or globally."""
    if not (payload.question or "").strip():
        raise HTTPException(status_code=400, detail="Please enter a question.")
    from app.services.agent import run_agent
    return await run_agent(
        db, current_user, payload.question.strip(),
        history=payload.history, context_dataset_id=payload.dataset_id,
    )


class CompareRequest(BaseModel):
    dataset_ids: List[int]


@router.post("/compare")
async def compare_datasets_endpoint(
    payload: CompareRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Compare 2–10 stored datasets side by side (profiles + combined chart + summary)."""
    from app.services.agent import run_compare
    from app.services.agent_tools import ToolError
    try:
        return await run_compare(db, current_user, payload.dataset_ids)
    except ToolError as e:
        raise HTTPException(status_code=400, detail=str(e))
