"""
Agent tool layer for the OpenData Hub AI Data Assistant.

Each tool is a REAL backend function (not a description). The agent/LLM decides
which tool to call and with what arguments; this module executes the actual work
against the existing services (search aggregator, collectors, PostgreSQL analytics,
export service) and returns structured results.

Security model:
- Every dataset-scoped tool enforces access control (owner / public / admin).
- query_dataset only ever runs validated, read-only SELECT statements.
- import/export are the only side-effecting tools and act solely on the user's
  own resources.
"""
from datetime import datetime, date
from decimal import Decimal
from typing import Dict, Any, List, Optional, Tuple
import threading

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.session import engine
from app.models.user import User
from app.models.dataset import Dataset, DatasetColumn
from app.models.query import Insight
from app.services.ai import AIService


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


class ToolError(Exception):
    """Raised by a tool when it cannot complete (surfaced to the user as a message)."""


# --------------------------------------------------------------------------- #
# Access control + dataset resolution
# --------------------------------------------------------------------------- #
def _is_admin(user: User) -> bool:
    try:
        return user.role.name == "ADMIN"
    except Exception:
        return False


def get_accessible_dataset(db: Session, user: User, dataset_id: int) -> Dataset:
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise ToolError(f"Dataset {dataset_id} was not found.")
    if ds.visibility == "PRIVATE" and ds.owner_id != user.id and not _is_admin(user):
        raise ToolError("You do not have permission to access that dataset.")
    return ds


def resolve_dataset(db: Session, user: User, ref: Any) -> Dataset:
    """Resolve a dataset by numeric id or (fuzzy) name, honouring permissions."""
    if ref is None:
        raise ToolError("No dataset was specified.")
    # numeric id (or string of digits)
    if isinstance(ref, int) or (isinstance(ref, str) and ref.strip().isdigit()):
        return get_accessible_dataset(db, user, int(ref))
    # name match among datasets the user can see
    name = str(ref).strip().lower()
    visible = db.query(Dataset).filter(
        (Dataset.owner_id == user.id) | (Dataset.visibility == "PUBLIC")
    ).all()
    exact = [d for d in visible if d.name.lower() == name]
    partial = [d for d in visible if name in d.name.lower()]
    pick = (exact or partial)
    if not pick:
        raise ToolError(f"No accessible dataset matches '{ref}'.")
    # most recent match
    return sorted(pick, key=lambda d: d.id, reverse=True)[0]


def _require_ready(ds: Dataset) -> None:
    if ds.status != "SUCCESS":
        raise ToolError(
            f"Dataset '{ds.name}' is not ready yet (status: {ds.status}). "
            "It must finish processing before it can be analyzed."
        )


# --------------------------------------------------------------------------- #
# TOOLS
# --------------------------------------------------------------------------- #
async def search_public_datasets(db: Session, user: User, query: str) -> Dict[str, Any]:
    """Search approved public data sources for datasets matching a query."""
    from app.services.search_aggregator import SearchAggregator
    if not query or not query.strip():
        raise ToolError("Please provide something to search for.")
    results = await SearchAggregator.search(query)
    out = [{
        "source_type": r.source_type,
        "dataset_name": r.dataset_name,
        "indicator": r.indicator,
        "description": (r.description or "")[:200],
        "requires_key": r.requires_key,
    } for r in results[:8]]
    return {"query": query, "count": len(out), "results": out}


def import_public_dataset(db: Session, user: User, source_type: str,
                          dataset_name: str, indicator: Optional[str] = None,
                          indicator_name: Optional[str] = None) -> Dict[str, Any]:
    """Import a dataset from an approved public source into the platform.

    Runs the collector in a background thread (collectors fetch + clean + load,
    which can take time) and returns immediately so the chat stays responsive.
    """
    from app.api.ingestion import COLLECTOR_REGISTRY, KEY_REQUIRED_SOURCES, run_collector_job
    from app.api.settings import get_user_api_key

    src = (source_type or "").upper()
    if src not in COLLECTOR_REGISTRY:
        raise ToolError(
            f"Unknown source '{source_type}'. Approved sources: {', '.join(COLLECTOR_REGISTRY)}."
        )
    if src in KEY_REQUIRED_SOURCES and not get_user_api_key(db, user.id, src):
        raise ToolError(
            f"{src} needs an API key. Add it on the API Connections page, then try again."
        )

    options: Dict[str, Any] = {}
    if indicator:
        options["indicator"] = indicator
    if indicator_name:
        options["indicator_name"] = indicator_name
    elif dataset_name:
        options["indicator_name"] = dataset_name

    # Fire-and-forget background collection (its own DB session + key injection).
    threading.Thread(
        target=run_collector_job,
        args=(src, dataset_name, options, user.id),
        daemon=True,
    ).start()

    return {
        "status": "IMPORT_STARTED",
        "source_type": src,
        "dataset_name": dataset_name,
        "message": (
            f"Started importing '{dataset_name}' from {src}. It is processing in the "
            "background and will appear in Data Explorer / My Workspaces shortly."
        ),
    }


def list_my_datasets(db: Session, user: User) -> Dict[str, Any]:
    """List datasets the current user can analyze (their own + public)."""
    rows = db.query(Dataset).filter(
        (Dataset.owner_id == user.id) | (Dataset.visibility == "PUBLIC")
    ).order_by(Dataset.id.desc()).limit(50).all()
    return {"datasets": [{
        "id": d.id, "name": d.name, "status": d.status,
        "rows": d.row_count, "columns": d.column_count,
        "quality_score": d.data_quality_score, "source_type": d.source_type,
        "owned": d.owner_id == user.id,
    } for d in rows]}


def get_dataset_schema(db: Session, user: User, dataset_id: int) -> Dict[str, Any]:
    """Return a dataset's column names and detected types (for grounding queries)."""
    ds = get_accessible_dataset(db, user, dataset_id)
    cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == ds.id).all()
    return {
        "dataset_id": ds.id, "name": ds.name, "status": ds.status,
        "columns": [{
            "name": c.column_name, "label": c.original_column_name,
            "type": c.data_type, "missing": c.missing_count, "unique": c.unique_count,
        } for c in cols],
    }


async def query_dataset(db: Session, user: User, dataset_id: int, question: str) -> Dict[str, Any]:
    """Answer a natural-language question about a stored dataset with read-only SQL."""
    ds = get_accessible_dataset(db, user, dataset_id)
    _require_ready(ds)
    cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == ds.id).all()
    if not cols:
        raise ToolError("This dataset has no column metadata to query.")
    valid = [c.column_name for c in cols]

    sql = await AIService.generate_sql_query(ds.id, question, cols)
    if sql == "UNSUPPORTED":
        return {"dataset_id": ds.id, "answerable": False,
                "message": "This dataset does not contain enough information to answer that."}

    ok, err = AIService.validate_sql_query(sql, ds.id, valid)
    if not ok:
        raise ToolError(f"Generated query was blocked by the safety filter: {err}")

    try:
        headers, rows = _execute_readonly_sql(sql)
    except Exception as first_err:
        repaired = await AIService.repair_sql_query(ds.id, question, cols, sql, str(first_err))
        if repaired:
            ok2, err2 = AIService.validate_sql_query(repaired, ds.id, valid)
            if ok2:
                try:
                    sql = repaired
                    headers, rows = _execute_readonly_sql(sql)
                except Exception as second_err:
                    raise ToolError(f"Failed to run the query: {second_err}")
            else:
                raise ToolError(f"Failed to run the query: {first_err}")
        else:
            raise ToolError(f"Failed to run the query: {first_err}")

    return {"dataset_id": ds.id, "answerable": True, "sql": sql,
            "columns": headers, "row_count": len(rows), "rows": rows[:100]}


def _execute_readonly_sql(sql: str) -> Tuple[List[str], List[Dict[str, Any]]]:
    rows: List[Dict[str, Any]] = []
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY;"))
        res = conn.execute(text(sql))
        headers = list(res.keys())
        for row in res:
            rows.append({h: _json_safe(v) for h, v in zip(headers, row)})
    return headers, rows


def get_dataset_summary(db: Session, user: User, dataset_id: int) -> Dict[str, Any]:
    """Summarize a dataset: size, quality, column types, and generated insights."""
    ds = get_accessible_dataset(db, user, dataset_id)
    cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == ds.id).all()
    insights = db.query(Insight).filter(Insight.dataset_id == ds.id).all()
    by_type: Dict[str, List[str]] = {}
    for c in cols:
        by_type.setdefault(c.data_type, []).append(c.original_column_name)
    return {
        "dataset_id": ds.id, "name": ds.name, "status": ds.status,
        "rows": ds.row_count, "columns": ds.column_count,
        "quality_score": ds.data_quality_score,
        "column_types": by_type,
        "insights": [{"type": i.insight_type, "text": i.insight_text} for i in insights],
    }


def _resolve_column(cols: List[DatasetColumn], ref: Optional[str]) -> Optional[str]:
    if not ref:
        return None
    r = str(ref).strip().lower()
    for c in cols:
        if c.column_name.lower() == r:
            return c.column_name
    for c in cols:
        if c.original_column_name.lower() == r:
            return c.column_name
    for c in cols:  # loose contains
        if r in c.original_column_name.lower() or r in c.column_name.lower():
            return c.column_name
    raise ToolError(f"Column '{ref}' not found. Available: "
                    + ", ".join(c.original_column_name for c in cols))


def create_chart(db: Session, user: User, dataset_id: int, chart_type: str,
                 x_column: str, y_column: Optional[str] = None,
                 aggregation: Optional[str] = None) -> Dict[str, Any]:
    """Generate aggregated chart data (labels + values) for a dataset.

    Mirrors the /visualizations endpoint's safe, parameterized SQL building:
    columns are validated against the dataset's metadata (no SQL injection).
    """
    ds = get_accessible_dataset(db, user, dataset_id)
    _require_ready(ds)
    cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == ds.id).all()
    if not cols:
        raise ToolError("This dataset has no columns to chart.")

    ctype = (chart_type or "bar").lower()
    xcol = _resolve_column(cols, x_column)
    ycol = _resolve_column(cols, y_column) if y_column else None

    agg = (aggregation or "").upper() or None
    if agg is None and ctype != "scatter":
        agg = "SUM" if ctype in ("bar", "pie") else ("AVG" if ctype == "line" else "COUNT")
    agg_funcs = {"COUNT", "SUM", "AVG", "MIN", "MAX"}

    table = f"dataset_{ds.id}"
    xq = f'"{xcol}"'
    if agg and agg in agg_funcs and ctype != "scatter":
        if ycol:
            select = f"SELECT {xq} as label, {agg}(\"{ycol}\") as value"
        else:
            select = f"SELECT {xq} as label, {agg}(*) as value"
        group = f"GROUP BY {xq} ORDER BY label ASC"
    else:
        select = f'SELECT {xq} as label, "{ycol}" as value' if ycol else f"SELECT {xq} as label"
        group = ""
    query = f"SELECT * FROM ({select} FROM data.{table} {group}) sub LIMIT 500;"

    try:
        labels, values = [], []
        with engine.connect() as conn:
            for row in conn.execute(text(query)):
                labels.append(_json_safe(row[0]))
                if len(row) > 1:
                    values.append(_json_safe(row[1]))
    except Exception as e:
        raise ToolError(f"Could not build the chart: {e}")

    return {"dataset_id": ds.id, "chart_type": ctype, "x_column": xcol,
            "y_column": ycol, "aggregation": agg, "labels": labels, "values": values}


_PREFERRED_METRIC_HINTS = ("value", "revenue", "amount", "total", "population",
                           "gdp", "count", "price", "sales", "profit", "income", "score")


def _primary_numeric(cols: List[DatasetColumn]):
    """Pick the most representative numeric column of a dataset for comparison."""
    nums = [c for c in cols if c.data_type == "NUMERIC"
            and not any(t in c.column_name.lower() for t in ("year", "_id", "code", "month"))]
    if not nums:
        nums = [c for c in cols if c.data_type == "NUMERIC"]
    if not nums:
        return None
    for hint in _PREFERRED_METRIC_HINTS:
        for c in nums:
            if hint in c.column_name.lower() or hint in c.original_column_name.lower():
                return c
    return max(nums, key=lambda c: c.unique_count)


def compare_datasets(db: Session, user: User, dataset_ids: List[int]) -> Dict[str, Any]:
    """Build a side-by-side comparison of 2–10 datasets: profile stats per dataset
    plus a combined chart of each dataset's primary numeric metric (average)."""
    ids = [int(i) for i in (dataset_ids or [])]
    if len(ids) < 2:
        raise ToolError("Select at least 2 datasets to compare.")
    if len(ids) > 10:
        raise ToolError("You can compare at most 10 datasets at once.")

    profiles = []
    chart_labels, chart_values = [], []
    for did in ids:
        ds = get_accessible_dataset(db, user, did)
        _require_ready(ds)
        cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == ds.id).all()
        metric = _primary_numeric(cols)
        stat = {}
        if metric:
            try:
                with engine.connect() as conn:
                    row = conn.execute(text(
                        f'SELECT AVG("{metric.column_name}"), MIN("{metric.column_name}"), '
                        f'MAX("{metric.column_name}"), SUM("{metric.column_name}") '
                        f'FROM data.dataset_{ds.id}')).fetchone()
                stat = {"metric": metric.original_column_name,
                        "avg": _json_safe(row[0]), "min": _json_safe(row[1]),
                        "max": _json_safe(row[2]), "sum": _json_safe(row[3])}
                if row[0] is not None:
                    chart_labels.append(ds.name)
                    chart_values.append(_json_safe(row[0]))
            except Exception:
                stat = {}
        profiles.append({
            "dataset_id": ds.id, "name": ds.name, "rows": ds.row_count,
            "columns": ds.column_count, "quality_score": ds.data_quality_score,
            "metric": stat,
        })

    chart = None
    if len(chart_values) >= 2:
        chart = {"chart_type": "bar", "x_column": "dataset",
                 "y_column": "avg of primary metric",
                 "labels": chart_labels, "values": chart_values}
    return {"profiles": profiles, "chart": chart, "count": len(profiles)}


def export_dataset(db: Session, user: User, dataset_id: int, format: str) -> Dict[str, Any]:
    """Export a dataset/report to excel, pdf, or zip and return a download URL."""
    from app.services.exports import ExportService
    from app.services.storage import StorageService
    from app.models.query import Export
    from app.models.other import AuditLog

    ds = get_accessible_dataset(db, user, dataset_id)
    _require_ready(ds)
    fmt = (format or "").lower()
    gen = {
        "excel": ("XLSX", ExportService.generate_excel),
        "xlsx": ("XLSX", ExportService.generate_excel),
        "pdf": ("PDF", ExportService.generate_pdf),
        "zip": ("ZIP", ExportService.generate_zip_package),
    }.get(fmt)
    if not gen:
        raise ToolError("Supported export formats are: excel, pdf, zip.")
    export_type, fn = gen
    try:
        path = fn(db, ds.id, user.id)
    except Exception as e:
        raise ToolError(f"Export failed: {e}")

    rec = Export(user_id=user.id, dataset_id=ds.id, export_type=export_type,
                 storage_path=path, status="SUCCESS")
    db.add(rec)
    db.add(AuditLog(user_id=user.id, action=f"EXPORT_{export_type}",
                    details=f"Agent export {export_type} for dataset {ds.id}"))
    db.commit()
    db.refresh(rec)
    return {"dataset_id": ds.id, "format": export_type, "export_id": rec.id,
            "download_url": StorageService.get_download_url(path), "status": "SUCCESS"}
