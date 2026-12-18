from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel
from app.database.session import get_db, engine
from app.models.user import User
from app.models.dataset import DatasetColumn
from app.api.analytics import check_dataset_access
from app.security.auth import get_current_user

router = APIRouter(prefix="/api/datasets/{dataset_id}/visualizations", tags=["visualizations"])

class ChartConfig(BaseModel):
    chart_type: str  # 'bar', 'line', 'scatter', 'pie', 'histogram'
    x_column: str
    y_column: Optional[str] = None
    aggregation: Optional[str] = None  # 'COUNT', 'SUM', 'AVG', 'MIN', 'MAX', None
    filter_column: Optional[str] = None
    filter_value: Optional[str] = None

@router.get("")
def suggest_visualizations(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_dataset_access(dataset_id, db, current_user)
    columns = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()

    numeric_cols = [c for c in columns if c.data_type == "NUMERIC"]
    date_cols = [c for c in columns if c.data_type == "DATETIME"]
    cat_cols = [c for c in columns if c.data_type == "CATEGORICAL"]

    # A numeric column named like a year/month/quarter is temporal for charting
    # purposes (e.g. World Bank data stores the year as an integer). Treating it
    # as a time axis lets us suggest an accurate trend line instead of a scatter.
    def _looks_temporal(col) -> bool:
        name = f"{col.column_name} {col.original_column_name}".lower()
        return any(tok in name for tok in ("year", "yr", "month", "quarter", "week", "date", "period"))

    temporal_numeric = [c for c in numeric_cols if _looks_temporal(c)]
    temporal_cols = date_cols + temporal_numeric
    # Numeric measures that are NOT the temporal axis (the actual values to plot)
    measure_cols = [c for c in numeric_cols if c not in temporal_numeric]

    suggestions = []

    # 1. Temporal (date or year) + Numeric measure -> Line/Trend Chart
    if temporal_cols and measure_cols:
        suggestions.append({
            "id": "date_line",
            "title": f"Trend: {measure_cols[0].original_column_name} over {temporal_cols[0].original_column_name}",
            "chart_type": "line",
            "x_column": temporal_cols[0].column_name,
            "y_column": measure_cols[0].column_name,
            "aggregation": "AVG"
        })

    # Prefer real measures (non-temporal numerics) as the value axis; fall back to
    # all numerics if every numeric column happens to be temporal.
    measures = measure_cols if measure_cols else numeric_cols

    # 2. Categorical + Measure -> Bar Chart
    if cat_cols and measures:
        suggestions.append({
            "id": "cat_bar",
            "title": f"Comparison: {measures[0].original_column_name} by {cat_cols[0].original_column_name}",
            "chart_type": "bar",
            "x_column": cat_cols[0].column_name,
            "y_column": measures[0].column_name,
            "aggregation": "SUM"
        })

    # 3. Small Categorical Set + Measure -> Pie/Donut
    for cat in cat_cols:
        if cat.unique_count <= 8 and measures:
            suggestions.append({
                "id": f"cat_pie_{cat.column_name}",
                "title": f"Distribution: {measures[0].original_column_name} across {cat.original_column_name}",
                "chart_type": "pie",
                "x_column": cat.column_name,
                "y_column": measures[0].column_name,
                "aggregation": "SUM"
            })
            break # Just one suggestion for pie

    # 4. Measure + Measure -> Scatter Plot
    if len(measures) >= 2:
        suggestions.append({
            "id": "num_scatter",
            "title": f"Correlation: {measures[0].original_column_name} vs {measures[1].original_column_name}",
            "chart_type": "scatter",
            "x_column": measures[0].column_name,
            "y_column": measures[1].column_name,
            "aggregation": None
        })

    # 5. Measure -> Histogram
    if measures:
        suggestions.append({
            "id": "num_hist",
            "title": f"Distribution of {measures[0].original_column_name}",
            "chart_type": "histogram",
            "x_column": measures[0].column_name,
            "y_column": None,
            "aggregation": "COUNT"
        })

    return suggestions

@router.post("")
def generate_chart_data(
    dataset_id: int,
    config: ChartConfig,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    check_dataset_access(dataset_id, db, current_user)
    table_name = f"dataset_{dataset_id}"

    # 1. Validate Columns to prevent SQL injection
    columns = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()
    valid_cols = {c.column_name: c.data_type for c in columns}

    if config.x_column not in valid_cols:
        raise HTTPException(status_code=400, detail=f"Invalid X-column: '{config.x_column}'")

    if config.y_column and config.y_column not in valid_cols:
        raise HTTPException(status_code=400, detail=f"Invalid Y-column: '{config.y_column}'")

    if config.filter_column and config.filter_column not in valid_cols:
        raise HTTPException(status_code=400, detail=f"Invalid filter column: '{config.filter_column}'")

    # 2. Build SQL statement
    x_col = f'"{config.x_column}"'
    y_col = f'"{config.y_column}"' if config.y_column else None

    # Grouping/Aggregation logic
    agg_funcs = {'COUNT', 'SUM', 'AVG', 'MIN', 'MAX'}
    agg = config.aggregation.upper() if config.aggregation else None

    select_query = ""
    group_clause = ""
    where_clause = ""
    params = {}

    # Apply filter if provided
    if config.filter_column:
        where_clause = f'WHERE "{config.filter_column}" = :filter_val'
        params["filter_val"] = config.filter_value

    if agg and agg in agg_funcs:
        if not y_col:
            # COUNT(1) or COUNT(*)
            select_query = f"SELECT {x_col} as label, {agg}(*) as value"
        else:
            select_query = f"SELECT {x_col} as label, {agg}({y_col}) as value"
        group_clause = f"GROUP BY {x_col} ORDER BY label ASC"
    else:
        # Non-aggregated (e.g. Scatter or raw points)
        if y_col:
            select_query = f"SELECT {x_col} as label, {y_col} as value"
        else:
            select_query = f"SELECT {x_col} as label"

    query_str = f"SELECT * FROM ({select_query} FROM data.{table_name} {where_clause} {group_clause}) as sub LIMIT 500;"

    try:
        with engine.connect() as conn:
            res = conn.execute(text(query_str), params)
            labels = []
            values = []

            for row in res:
                labels.append(row[0])
                if len(row) > 1:
                    values.append(row[1])

            return {
                "success": True,
                "config": config,
                "labels": labels,
                "values": values
            }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate chart data from SQL query: {str(e)}"
        )
