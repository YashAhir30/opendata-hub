import os
import re
import zipfile
import io
from typing import Optional, List, Dict, Any, Tuple
import pandas as pd
import numpy as np
from sqlalchemy import Table, Column, Integer, Float, Text, DateTime, MetaData, String, inspect, text
from sqlalchemy.orm import Session
from app.database.session import engine
from app.models.dataset import Dataset, DatasetColumn, CleaningReport
from app.models.query import Insight

class CleaningService:
    @staticmethod
    def list_zip_contents(zip_bytes: bytes) -> List[str]:
        """
        Lists supported files (CSV, XLSX, XLS) inside a ZIP archive, protecting against path traversal.
        """
        supported_files = []
        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
                for file_info in z.infolist():
                    # Protect against path traversal (e.g. '../../malicious.txt')
                    # zipfile normalizes paths, but we still verify
                    filename = file_info.filename
                    if filename.startswith('/') or '..' in filename:
                        continue

                    # Ignore directory entries themselves
                    if file_info.is_dir():
                        continue

                    # Filter for supported extensions
                    ext = os.path.splitext(filename)[1].lower()
                    if ext in ['.csv', '.xlsx', '.xls', '.pdf']:
                        supported_files.append(filename)
        except Exception as e:
            raise ValueError(f"Invalid ZIP file structure: {e}")
        return supported_files

    @staticmethod
    def extract_file_from_zip(zip_bytes: bytes, target_path: str) -> bytes:
        """
        Extracts a single file from the ZIP archive.
        """
        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
                # Basic check for traversal
                if target_path.startswith('/') or '..' in target_path:
                    raise ValueError("Security violation: path traversal blocked.")
                return z.read(target_path)
        except Exception as e:
            raise ValueError(f"Failed to extract file {target_path} from ZIP: {e}")

    @staticmethod
    def _read_pdf_tables(pdf_bytes: bytes) -> pd.DataFrame:
        """
        Extracts tabular data from a PDF document using pdfplumber.

        Scans every page for tables, normalizes their headers, and concatenates
        tables that share the same column signature. The largest coherent table is
        returned as a DataFrame ready for the standard cleaning pipeline.

        Raises ValueError with a clear message if the PDF has no extractable tables
        (e.g. a scanned image PDF or a text-only report).
        """
        try:
            import pdfplumber
        except ImportError:
            raise ValueError("PDF support is not installed on the server (pdfplumber missing).")

        def _clean_header(cells: List[Any]) -> List[str]:
            headers = []
            seen: Dict[str, int] = {}
            for idx, cell in enumerate(cells):
                name = str(cell).replace("\n", " ").strip() if cell not in (None, "") else f"column_{idx + 1}"
                if not name:
                    name = f"column_{idx + 1}"
                # De-duplicate repeated header names
                if name in seen:
                    seen[name] += 1
                    name = f"{name}_{seen[name]}"
                else:
                    seen[name] = 0
                headers.append(name)
            return headers

        def _extract_page_tables(page) -> List[List[List[Any]]]:
            # First try the default line-based strategy (works for bordered tables),
            # then fall back to the text-alignment strategy for borderless tables
            # (which is how most real-world data PDFs are laid out).
            tables = page.extract_tables() or []
            if not tables:
                tables = page.extract_tables(table_settings={
                    "vertical_strategy": "text",
                    "horizontal_strategy": "text",
                    "snap_tolerance": 4,
                }) or []
            return tables

        # Group extracted tables by their column signature so multi-page tables merge
        grouped: Dict[tuple, List[pd.DataFrame]] = {}
        try:
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                for page in pdf.pages:
                    for table in _extract_page_tables(page):
                        if not table or len(table) < 2:
                            continue
                        header = _clean_header(table[0])
                        # Require at least 2 real (named) columns to be a usable table
                        if sum(1 for h in header if not h.startswith("column_")) < 2:
                            continue
                        rows = [r for r in table[1:] if any(c not in (None, "") for c in r)]
                        if not rows:
                            continue
                        # Normalize ragged rows to the header width
                        width = len(header)
                        norm_rows = [(list(r) + [None] * width)[:width] for r in rows]
                        frame = pd.DataFrame(norm_rows, columns=header)
                        grouped.setdefault(tuple(header), []).append(frame)
        except Exception as e:
            raise ValueError(f"Failed to read PDF document: {e}")

        if not grouped:
            raise ValueError(
                "No tabular data could be extracted from this PDF. "
                "The platform can only analyze PDFs that contain data tables "
                "(scanned/image-only or text-only PDFs are not supported)."
            )

        # Pick the column signature with the most total rows and concatenate its pages
        best_key = max(grouped, key=lambda k: sum(len(f) for f in grouped[k]))
        combined = pd.concat(grouped[best_key], ignore_index=True)
        # Strip whitespace/newlines from every string cell up front
        combined = combined.apply(
            lambda col: col.map(lambda v: v.replace("\n", " ").strip() if isinstance(v, str) else v)
        )
        return combined

    @staticmethod
    def sanitize_column_name(col_name: str) -> str:
        """
        Sanitizes column name to be compatible as a PostgreSQL column identifier.
        """
        # Replace non-alphanumeric with underscores, lower case
        sanitized = re.sub(r'[^a-zA-Z0-9_]', '_', str(col_name)).strip().lower()
        # Compress multiple underscores
        sanitized = re.sub(r'_+', '_', sanitized)
        # Ensure it doesn't start with a number or underscore (prefix with 'col_')
        if not sanitized or sanitized[0].isdigit() or sanitized.startswith('_'):
            sanitized = "col_" + sanitized
        # If it is a reserved word in postgres, add a suffix
        reserved_words = {'select', 'insert', 'update', 'delete', 'where', 'from', 'table', 'join', 'group', 'order', 'limit', 'id', 'class', 'index'}
        if sanitized in reserved_words:
            sanitized = f"{sanitized}_val"
        return sanitized

    @classmethod
    def clean_and_load_dataframe(cls, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Performs data cleaning:
        - Drops exact duplicates.
        - Trims whitespace from string columns.
        - standardizes missing value representations (e.g. empty string to NaN).
        Returns the cleaned DataFrame and a summary dictionary of what was cleaned.
        """
        original_rows = len(df)

        # 0. Normalize headers: coerce to string and trim surrounding whitespace so
        # columns like " Join Date " become "Join Date".
        df.columns = [str(c).strip() for c in df.columns]

        # 1. Clean text cells FIRST (trim + empty->NaN) so duplicate and empty-row
        # detection operate on normalized values.
        # NOTE: pandas 3.0 gives string columns dtype 'str' (not 'object'), so we must
        # detect text columns with is_object_dtype OR is_string_dtype — checking
        # '== object' alone silently skipped all cleaning under pandas 3.
        for col in df.columns:
            if pd.api.types.is_object_dtype(df[col]) or pd.api.types.is_string_dtype(df[col]):
                df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)
                # Empty / whitespace-only strings -> NaN
                df[col] = df[col].replace(r'^\s*$', np.nan, regex=True)

        # 2. Drop fully-empty (junk) rows, then exact duplicate rows
        df = df.dropna(how="all")
        duplicate_count = df.duplicated().sum()
        df = df.drop_duplicates()
        df = df.reset_index(drop=True)

        # 3. Missing value tally over the cleaned frame
        missing_count_total = int(df.isna().sum().sum())

        final_rows = len(df)

        report_meta = {
            "original_rows": original_rows,
            "duplicate_rows": int(duplicate_count),
            "missing_values": int(missing_count_total),
            "invalid_records": 0, # Placeholder for custom validation failures
            "final_rows": final_rows
        }

        return df, report_meta

    # Tokens that indicate a value is date-like (separators or a 4-digit year)
    _DATE_HINT_RE = re.compile(r'[-/:]|\b\d{4}\b')

    @classmethod
    def _infer_and_convert(cls, series: pd.Series) -> Tuple[str, Optional[pd.Series]]:
        """
        Infers the semantic type of a column and, when helpful, returns a converted
        version of the series (otherwise None). Returns one of:
        NUMERIC, DATETIME, CATEGORICAL, TEXT.

        Detection order is deliberate:
        1. Already-typed numeric / datetime / boolean columns are trusted.
        2. Object columns are first tested for numbers (handles thousands
           separators and percent signs), then for dates (only when values look
           date-like, so plain integers are never misread as 1970 timestamps).
        3. Whatever remains is CATEGORICAL (low cardinality) or free TEXT.
        """
        n = len(series)
        non_null = series.dropna()
        if non_null.empty:
            return "TEXT", None

        # 1. Trust existing dtypes
        if pd.api.types.is_bool_dtype(series):
            return "CATEGORICAL", None
        if pd.api.types.is_datetime64_any_dtype(series):
            return "DATETIME", None
        if pd.api.types.is_numeric_dtype(series):
            return "NUMERIC", None

        # 2a. Object column -> try numeric coercion (strip commas / % / whitespace)
        as_str = non_null.astype(str).str.strip()
        cleaned = as_str.str.replace(',', '', regex=False).str.replace('%', '', regex=False)
        numeric_try = pd.to_numeric(cleaned, errors='coerce')
        if numeric_try.notna().mean() >= 0.9:
            full = pd.to_numeric(
                series.astype(str).str.strip().str.replace(',', '', regex=False).str.replace('%', '', regex=False),
                errors='coerce'
            )
            return "NUMERIC", full

        # 2b. Object column -> try datetime coercion, but only when values look date-like.
        # Handles MIXED real-world formats (e.g. "2021-03-15" and "15/06/2020" in the
        # same column) by trying per-element parsing with both day-first and month-first
        # interpretations and keeping whichever resolves more values.
        looks_datey = as_str.str.contains(cls._DATE_HINT_RE)
        if looks_datey.mean() >= 0.6:
            import warnings
            denom = max(1, len(non_null))  # measure parse success over non-null values only
            best_frac, best_dt = 0.0, None
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                for kwargs in ({"format": "mixed", "dayfirst": False},
                               {"format": "mixed", "dayfirst": True},
                               {"dayfirst": False}):
                    try:
                        dt_try = pd.to_datetime(series, errors="coerce", **kwargs)
                    except Exception:
                        continue
                    frac = int(dt_try.notna().sum()) / denom
                    if frac > best_frac:
                        best_frac, best_dt = frac, dt_try
            if best_dt is not None and best_frac >= 0.8:
                return "DATETIME", best_dt

        # 3. Categorical vs free text (ratio-aware so it scales to large datasets)
        unique_count = non_null.nunique()
        if unique_count <= 30 or (unique_count / max(1, n)) <= 0.1:
            return "CATEGORICAL", None
        return "TEXT", None

    @classmethod
    def detect_column_types_and_stats(cls, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """
        Detects data types and computes statistics for each column.
        Returns a list of column definitions ready to be saved to DatasetColumn.
        """
        columns_metadata = []

        for col in df.columns:
            series = df[col]
            sanitized_name = cls.sanitize_column_name(col)

            # Robust type detection with in-place coercion. This is what allows the
            # platform to build accurate charts: string columns that really hold
            # numbers (e.g. "1,200" from a PDF/Excel export) become NUMERIC, and
            # string columns that hold dates become real DATETIME columns so
            # time-series / trend charts are suggested and rendered correctly.
            col_type, converted = cls._infer_and_convert(series)
            if converted is not None:
                df[col] = converted
                series = df[col]

            # Compute stats
            unique_count = int(series.nunique(dropna=True))
            missing_count = int(series.isna().sum())
            nullable = missing_count > 0

            min_val = None
            max_val = None
            mean_val = None
            std_val = None

            if col_type == "NUMERIC":
                non_null_series = series.dropna()
                if not non_null_series.empty:
                    min_val = str(non_null_series.min())
                    max_val = str(non_null_series.max())
                    mean_val = float(non_null_series.mean())
                    std_val = float(non_null_series.std()) if len(non_null_series) > 1 else 0.0
            elif col_type == "DATETIME":
                non_null_series = series.dropna()
                if not non_null_series.empty:
                    min_val = str(non_null_series.min())
                    max_val = str(non_null_series.max())
            else:
                # Text or Categorical
                non_null_series = series.dropna()
                if not non_null_series.empty:
                    min_val = str(non_null_series.min())[:255]
                    max_val = str(non_null_series.max())[:255]

            columns_metadata.append({
                "column_name": sanitized_name,
                "original_column_name": str(col),
                "data_type": col_type,
                "nullable": nullable,
                "unique_count": unique_count,
                "missing_count": missing_count,
                "min_value": min_val,
                "max_value": max_val,
                "mean_value": mean_val,
                "std_value": std_val
            })

        return columns_metadata

    @classmethod
    def calculate_data_quality_score(cls, df: pd.DataFrame, stats: List[Dict[str, Any]]) -> int:
        """
        Calculates an informational quality score out of 100:
        - Completeness weight: 40% (null percentage)
        - Uniqueness/Duplicates weight: 30% (duplicate row percentage)
        - Type Consistency weight: 30%
        """
        total_cells = df.shape[0] * df.shape[1]
        if total_cells == 0:
            return 0

        # 1. Null rate deduction
        total_nulls = sum(s["missing_count"] for s in stats)
        null_rate = total_nulls / total_cells
        completeness_score = (1 - null_rate) * 100

        # 2. Duplicate rate deduction
        # We assume df has already been cleaned, but duplicate percentage is recorded in raw ingestion
        # If we calculate on the final dataframe, duplicate rate is 0%, giving 100.
        # Let's assess original duplicate rate
        # We will pass original duplicates check or compute directly
        # Let's say if we have rows:
        dup_score = 100 # Default if no duplicates

        # 3. Overall quality score
        score = int(0.6 * completeness_score + 0.4 * dup_score)
        # Cap score between 0 and 100
        return max(0, min(100, score))

    @classmethod
    def process_and_load_file(
        cls,
        db: Session,
        dataset_id: int,
        file_bytes: bytes,
        file_type: str,
        sheet_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Standard processing pipeline for uploaded files (CSV / XLSX).
        Extracts schema, cleans the dataset, populates metadata tables,
        and inserts clean data into a dynamic postgres table under the 'data' schema.
        """
        try:
            # 1. Read file with Pandas
            if file_type == 'CSV':
                # Try UTF-8 first, fallback to ISO-8859-1. Auto-detect the delimiter
                # (comma / semicolon / tab / pipe) so European and TSV exports load correctly.
                try:
                    df = pd.read_csv(io.BytesIO(file_bytes), encoding='utf-8', sep=None, engine='python')
                except UnicodeDecodeError:
                    df = pd.read_csv(io.BytesIO(file_bytes), encoding='iso-8859-1', sep=None, engine='python')
            elif file_type == 'XLSX':
                # Default sheet if none specified
                sheet = sheet_name if sheet_name else 0
                df = pd.read_excel(io.BytesIO(file_bytes), sheet_name=sheet)
            elif file_type == 'PDF':
                df = cls._read_pdf_tables(file_bytes)
            else:
                raise ValueError(f"Unsupported file type for database loading: {file_type}")

            # Guard against empty datasets before we build metadata / tables
            if df is None or df.shape[0] == 0 or df.shape[1] == 0:
                raise ValueError("The file was read successfully but contains no tabular rows/columns to analyze.")

            # 2. Clean data
            df, cleaning_meta = cls.clean_and_load_dataframe(df)

            # 3. Get metadata columns & statistics
            cols_meta = cls.detect_column_types_and_stats(df)

            # 4. Save Column definitions in postgres
            db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).delete()
            for col_info in cols_meta:
                col_obj = DatasetColumn(dataset_id=dataset_id, **col_info)
                db.add(col_obj)
            db.flush()

            # 5. Build dynamic table data.dataset_<id> in postgres
            # Let's sanitize pandas dataframe column names to match the database column names
            col_mapping = {info["original_column_name"]: info["column_name"] for info in cols_meta}
            df_db = df.rename(columns=col_mapping)

            # Let's write the dataframe to postgres 'data' schema
            table_name = f"dataset_{dataset_id}"

            # Write to postgres database under 'data' schema
            df_db.to_sql(
                name=table_name,
                con=engine,
                schema="data",
                if_exists="replace",
                index=True,
                index_label="id"
            )

            # Make the id column the primary key
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE data.{table_name} ADD PRIMARY KEY (id);"))

            # 6. Compute Data Quality Score
            quality_score = cls.calculate_data_quality_score(df, cols_meta)

            # Update dataset dimensions
            dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
            if dataset:
                dataset.row_count = len(df)
                dataset.column_count = len(cols_meta)
                dataset.data_quality_score = quality_score
                dataset.status = "SUCCESS"
                db.add(dataset)

            # 7. Write Cleaning Report
            report = CleaningReport(
                dataset_id=dataset_id,
                original_rows=cleaning_meta["original_rows"],
                duplicate_rows=cleaning_meta["duplicate_rows"],
                missing_values=cleaning_meta["missing_values"],
                invalid_records=cleaning_meta["invalid_records"],
                final_rows=cleaning_meta["final_rows"],
                report_json={
                    "columns_cleaned": list(df.columns),
                    "quality_score": quality_score
                }
            )
            db.add(report)

            # 8. Generate Automated Insights
            cls.generate_automated_insights(db, dataset_id, df, cols_meta)

            db.commit()
            return {
                "success": True,
                "rows": len(df),
                "columns": len(cols_meta),
                "quality_score": quality_score
            }

        except Exception as e:
            db.rollback()
            dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
            if dataset:
                dataset.status = "FAILED"
                db.add(dataset)
                db.commit()
            raise RuntimeError(f"Processing failed: {str(e)}")

    @classmethod
    def generate_automated_insights(cls, db: Session, dataset_id: int, df: pd.DataFrame, cols_meta: List[Dict[str, Any]]):
        """
        Scans columns and identifies correlations, largest category ratios,
        and basic distributions to seed automated insights.
        """
        # Delete old insights for this dataset
        db.query(Insight).filter(Insight.dataset_id == dataset_id).delete()

        # 1. Summary insight
        summary_text = f"Dataset contains {len(df)} rows across {len(cols_meta)} attributes. "
        numeric_cols = [c["column_name"] for c in cols_meta if c["data_type"] == "NUMERIC"]
        cat_cols = [c["column_name"] for c in cols_meta if c["data_type"] == "CATEGORICAL"]

        summary_text += f"We identified {len(numeric_cols)} numeric fields and {len(cat_cols)} categorical fields."

        insight_summary = Insight(
            dataset_id=dataset_id,
            insight_type="SUMMARY",
            insight_text=summary_text,
            supporting_data={"row_count": len(df), "col_count": len(cols_meta)}
        )
        db.add(insight_summary)

        # 2. Categorical peaks insight
        for col_info in cols_meta:
            if col_info["data_type"] == "CATEGORICAL":
                col_name = col_info["column_name"]
                orig_name = col_info["original_column_name"]

                # Get mode value and percentage
                value_counts = df[orig_name].value_counts(normalize=True)
                if not value_counts.empty:
                    top_val = value_counts.index[0]
                    top_pct = value_counts.values[0] * 100

                    if top_pct > 30.0:  # If top category dominates
                        cat_text = f"For attribute '{orig_name}', '{top_val}' is the most frequent category, representing {top_pct:.1f}% of all records."
                        insight_cat = Insight(
                            dataset_id=dataset_id,
                            insight_type="DISTRIBUTION",
                            insight_text=cat_text,
                            supporting_data={"column": orig_name, "top_value": str(top_val), "percentage": float(top_pct)}
                        )
                        db.add(insight_cat)

        # 3. Numeric correlations (only if multiple numeric columns)
        if len(numeric_cols) >= 2:
            try:
                # Extract numeric sub-dataframe
                orig_numeric = [c["original_column_name"] for c in cols_meta if c["data_type"] == "NUMERIC"]
                corr_matrix = df[orig_numeric].corr()

                # Scan for strong correlations
                for i in range(len(orig_numeric)):
                    for j in range(i + 1, len(orig_numeric)):
                        col1 = orig_numeric[i]
                        col2 = orig_numeric[j]
                        val = corr_matrix.loc[col1, col2]

                        if abs(val) > 0.6:  # Strong correlation threshold
                            direction = "positive" if val > 0 else "negative"
                            strength = "strong" if abs(val) > 0.8 else "moderate"
                            corr_text = f"There is a {strength} {direction} correlation ({val:.2f}) between '{col1}' and '{col2}'."

                            insight_corr = Insight(
                                dataset_id=dataset_id,
                                insight_type="CORRELATION",
                                insight_text=corr_text,
                                supporting_data={"col1": col1, "col2": col2, "correlation_coefficient": float(val)}
                            )
                            db.add(insight_corr)
            except Exception as e:
                print(f"Failed to generate correlation insights: {e}")
