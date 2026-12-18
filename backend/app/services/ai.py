import re
import httpx
import json
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database.session import settings, engine
from app.models.dataset import DatasetColumn

class AIService:
    @staticmethod
    def _strip_sql_literals_and_quoted(sql: str) -> str:
        """Remove single-quoted strings and double-quoted identifiers for keyword scanning."""
        # Replace '...' (handling '') and "..." (handling "") with spaces
        no_sq = re.sub(r"'(?:''|[^'])*'", " '' ", sql)
        no_dq = re.sub(r'"(?:""|[^"])*"', ' "" ', no_sq)
        return no_dq

    @staticmethod
    def normalize_sql_columns(sql: str, columns: List[DatasetColumn]) -> str:
        """
        Rewrite quoted or case-mismatched column references (e.g. "Sales", "Category",
        or original_column_name like "Join Date") to the exact PostgreSQL column_name
        (e.g. "sales", "category", "join_date"), while leaving single-quoted string
        literals and comments untouched.
        """
        if not sql or not columns:
            return sql

        col_map: Dict[str, str] = {}
        for col in columns:
            col_map[col.column_name.lower()] = col.column_name
            if col.original_column_name:
                orig = col.original_column_name.strip().lower()
                col_map.setdefault(orig, col.column_name)
                col_map.setdefault(re.sub(r'\s+', '_', orig), col.column_name)

        # Tokenize SQL preserving comments, single-quoted strings, and double-quoted identifiers
        token_re = re.compile(
            r"(--[^\n]*|/\*[\s\S]*?\*/|'(?:''|[^'])*'|\"(?:(?:\"\"|[^\"])*)\")"
        )
        parts = token_re.split(sql)
        out: List[str] = []
        for idx, part in enumerate(parts):
            if not part:
                continue
            if part.startswith('"') and part.endswith('"') and len(part) >= 2:
                inner = part[1:-1].replace('""', '"')
                mapped = col_map.get(inner.strip().lower())
                if mapped:
                    out.append(f'"{mapped}"')
                else:
                    out.append(part)
            else:
                out.append(part)
        return "".join(out)

    @staticmethod
    def _get_sample_context(dataset_id: int, columns: List[DatasetColumn]) -> str:
        """Fetch distinct values for categorical columns and 2 sample rows for prompt grounding."""
        table_name = f"data.dataset_{dataset_id}"
        lines: List[str] = []
        try:
            with engine.connect() as conn:
                for col in columns:
                    if col.data_type == "CATEGORICAL" and (col.unique_count or 0) <= 25:
                        res = conn.execute(
                            text(f'SELECT DISTINCT "{col.column_name}" FROM {table_name} '
                                 f'WHERE "{col.column_name}" IS NOT NULL LIMIT 10;')
                        )
                        vals = [repr(str(r[0])) for r in res]
                        if vals:
                            lines.append(f'  - Distinct values for "{col.column_name}": {", ".join(vals)}')
                sample_res = conn.execute(text(f"SELECT * FROM {table_name} LIMIT 2;"))
                headers = list(sample_res.keys())
                sample_rows = [dict(zip(headers, [str(v) for v in row])) for row in sample_res]
                if sample_rows:
                    lines.append(f"  - Sample rows (exact column keys): {json.dumps(sample_rows)}")
        except Exception as e:
            print(f"[ai] Sample context fetch skipped for dataset {dataset_id}: {e}")
        return "\n".join(lines)

    @staticmethod
    def validate_sql_query(sql: str, dataset_id: int, columns: List[str]) -> Tuple[bool, str]:
        """
        Validates the generated SQL query for security:
        1. Single statement, read-only (SELECT or WITH...SELECT).
        2. Only references data.dataset_<id> / dataset_<id> (or CTE aliases declared in WITH).
        3. Contains no destructive statements or system table access.
        """
        cleaned = (sql or "").strip()
        if not cleaned:
            return False, "Empty SQL query."

        # Strip single trailing semicolon and reject multi-statement queries
        cleaned_no_semi = cleaned.rstrip("; \t\r\n")
        unquoted_scan = AIService._strip_sql_literals_and_quoted(cleaned_no_semi)
        if ";" in unquoted_scan:
            return False, "Multiple SQL statements are not allowed."

        sql_upper = cleaned_no_semi.upper()
        scan_upper = unquoted_scan.upper()

        # 1. Must start with SELECT (or WITH...SELECT)
        if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
            return False, "Query must start with SELECT or WITH."

        # 2. Destructive keyword check (scanned outside string/identifier literals)
        forbidden_keywords = [
            "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
            "CREATE", "GRANT", "REVOKE", "REPLACE", "MERGE", "EXECUTE",
            "EXEC", "CALL", "COPY", "VACUUM", "ANALYZE", "EXPLAIN",
            "PG_", "INFORMATION_SCHEMA", "DATABASE", "PASSWORD"
        ]
        for keyword in forbidden_keywords:
            pattern = r'\b' + re.escape(keyword) + r'\b'
            if re.search(pattern, scan_upper):
                return False, f"Security Violation: forbidden keyword '{keyword}' found in query."

        # 3. Collect any CTE names declared in WITH ... AS (...)
        cte_names = {
            m.lower()
            for m in re.findall(r'(?:\bWITH\b|,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(', scan_upper)
        }

        # Strip EXTRACT(... FROM ...), SUBSTRING(... FROM ...), TRIM(... FROM ...) so their
        # internal FROM clauses aren't mistaken for table references.
        table_scan = re.sub(
            r'\b(?:EXTRACT|SUBSTRING|TRIM)\s*\([^()]*\bFROM\b[^()]*\)',
            'FUNC()',
            sql_upper,
        )

        target_table = f"dataset_{dataset_id}"
        matches = re.findall(
            r'\b(?:FROM|JOIN)\s+(?:"?[a-zA-Z0-9_]+"?\.)?"?([a-zA-Z_][a-zA-Z0-9_]*)"?\b',
            table_scan,
        )

        if not matches:
            return False, "Query does not specify a valid target table."

        has_target = False
        for match in matches:
            ml = match.lower()
            if ml == target_table.lower():
                has_target = True
            elif ml in cte_names:
                continue
            else:
                return False, f"Security Violation: Query attempts to access table '{match}', but is restricted to '{target_table}'."

        if not has_target:
            return False, f"Query must reference target table '{target_table}'."

        return True, ""

    @staticmethod
    def _has_schema_overlap(question: str, columns: List[DatasetColumn]) -> bool:
        """Heuristic schema relevance check (used only when no LLM is configured)."""
        q = question.lower()
        q_clean = re.sub(r'[^\w\s]', '', q)
        q_words = set(q_clean.split())

        generic_keywords = {
            "count", "how", "many", "much", "total", "sum", "average", "avg", "min", "max",
            "highest", "lowest", "minimum", "maximum", "show", "list", "top", "limit",
            "record", "records", "row", "rows", "year", "date", "value", "column", "data",
            "select", "where", "group", "by", "order", "sort", "all", "what", "is", "are",
            "which", "filter", "find", "give", "me", "the", "of", "in", "for", "percentage",
            "percent", "ratio", "share", "done", "each", "per"
        }

        schema_keywords = set()
        for col in columns:
            schema_keywords.update(col.column_name.lower().split('_'))
            schema_keywords.update(col.original_column_name.lower().split())

        if any("population" in col.original_column_name.lower() or "population" in col.column_name.lower() for col in columns):
            schema_keywords.update(["population", "people", "pop", "inhabitants", "citizens", "populace"])
        if any("gdp" in col.original_column_name.lower() or "gdp" in col.column_name.lower() for col in columns):
            schema_keywords.update(["gdp", "income", "economy", "money", "gross", "domestic", "product"])
        if any("sales" in col.original_column_name.lower() or "sales" in col.column_name.lower() for col in columns):
            schema_keywords.update(["sales", "sell", "sells", "revenue", "purchase", "order", "sold", "profit"])
        if any("iris" in col.original_column_name.lower() or "iris" in col.column_name.lower() for col in columns):
            schema_keywords.update(["iris", "flower", "classification", "species", "petal", "sepal"])
        if any(col.column_name.lower() in ["country", "country_code", "region", "state"] for col in columns):
            schema_keywords.update(["india", "indian", "china", "chinese", "us", "usa", "american", "world", "region", "country", "state"])

        question_keywords = q_words - generic_keywords
        if not question_keywords:
            return True
        return any(
            word in sk or sk in word
            for word in question_keywords
            for sk in schema_keywords
        )

    @classmethod
    def _build_schema_prompt(cls, dataset_id: int, columns: List[DatasetColumn]) -> str:
        schema_desc = []
        for col in columns:
            desc = f'- "{col.column_name}" (Type: {col.data_type}'
            if col.original_column_name and col.original_column_name != col.column_name:
                desc += f', Label: {col.original_column_name}'
            if col.min_value or col.max_value:
                desc += f', Range: {col.min_value} to {col.max_value}'
            desc += ")"
            schema_desc.append(desc)

        schema_str = "\n".join(schema_desc)
        sample_ctx = cls._get_sample_context(dataset_id, columns)
        if sample_ctx:
            schema_str += f"\n\nTable sample context:\n{sample_ctx}"
        return schema_str

    @classmethod
    async def _call_llm(cls, prompt: str) -> Optional[str]:
        provider = (settings.AI_PROVIDER or "mock").lower()
        if not settings.AI_API_KEY:
            return None
        try:
            async with httpx.AsyncClient() as client:
                if provider == "gemini":
                    res = await client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{settings.AI_MODEL}:generateContent?key={settings.AI_API_KEY}",
                        json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
                        timeout=20.0,
                    )
                    if res.status_code == 200:
                        content = res.json()
                        return content["candidates"][0]["content"]["parts"][0]["text"].strip()
                    print(f"Gemini API status {res.status_code}: {res.text[:200]}")
                elif provider == "openai":
                    res = await client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
                        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}]},
                        timeout=20.0,
                    )
                    if res.status_code == 200:
                        return res.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print(f"LLM API request failed: {e}")
        return None

    @staticmethod
    def _clean_sql_output(sql: str) -> str:
        sql = re.sub(r'^```(?:sql)?\s*', '', sql.strip(), flags=re.IGNORECASE)
        sql = re.sub(r'\s*```$', '', sql)
        return sql.strip()

    @classmethod
    async def generate_sql_query(cls, dataset_id: int, question: str, columns: List[DatasetColumn]) -> str:
        """
        Generates a SQL query for PostgreSQL targeting data.dataset_<id>.
        Uses Gemini/OpenAI when configured, falling back to a rule-based parser.
        """
        table_name = f"data.dataset_{dataset_id}"
        provider = (settings.AI_PROVIDER or "mock").lower()
        use_llm = provider in ("gemini", "openai") and bool(settings.AI_API_KEY)

        if use_llm:
            schema_str = cls._build_schema_prompt(dataset_id, columns)
            exact_cols = ", ".join(f'"{c.column_name}"' for c in columns)
            system_prompt = f"""You are a PostgreSQL expert writing read-only analytical queries.
Table: {table_name}
Exact PostgreSQL column names (case-sensitive when double-quoted): {exact_cols}
Schema details:
{schema_str}

Write ONE PostgreSQL SELECT query that answers the user's question.
Follow these strict rules:
1. Return ONLY the raw SQL query. Do not wrap in markdown code blocks and do not add explanations.
2. Only write a SELECT (or WITH ... SELECT) statement. Never use INSERT, UPDATE, DELETE, DROP, etc.
3. Only query from table: {table_name}
4. CRITICAL: Use ONLY the exact lowercase PostgreSQL column names listed above in double quotes (e.g. "sales", "category"). NEVER use the capitalized Label names (e.g. do NOT write "Sales" or "Category").
5. For text/categorical filters, match case-insensitively using ILIKE or LOWER("col") = LOWER('value').
6. For percentage/share questions, cast numeric expressions with ::numeric or multiply by 100.0 and guard division with NULLIF(..., 0).
7. Limit responses to 100 rows maximum.
8. Only return the exact word UNSUPPORTED if the user's question is completely unrelated to this dataset's topic and columns (for example asking about GDP or malaria when the table only has sales data)."""

            raw = await cls._call_llm(f"System Guidelines:\n{system_prompt}\n\nUser Question:\n{question}")
            if raw:
                sql = cls._clean_sql_output(raw)
                if sql.upper() == "UNSUPPORTED":
                    return "UNSUPPORTED"
                return cls.normalize_sql_columns(sql, columns)

        # Heuristic / Mock fallback (check schema overlap only here so typos/values don't block the LLM)
        if not cls._has_schema_overlap(question, columns):
            return "UNSUPPORTED"
        return cls._generate_mock_sql(table_name, question, columns)

    @classmethod
    async def repair_sql_query(
        cls,
        dataset_id: int,
        question: str,
        columns: List[DatasetColumn],
        bad_sql: str,
        db_error: str,
    ) -> Optional[str]:
        """Ask the configured LLM once to fix a SQL query that failed in PostgreSQL."""
        provider = (settings.AI_PROVIDER or "mock").lower()
        if not (provider in ("gemini", "openai") and settings.AI_API_KEY):
            return None
        table_name = f"data.dataset_{dataset_id}"
        exact_cols = ", ".join(f'"{c.column_name}" ({c.data_type})' for c in columns)
        prompt = f"""Fix this PostgreSQL SELECT query so it runs without error.
Table: {table_name}
Exact PostgreSQL columns: {exact_cols}
User question: {question}
Failed SQL: {bad_sql}
PostgreSQL error: {db_error}

Return ONLY the corrected raw SQL SELECT query (no markdown, no explanation). Always use exact lowercase column names in double quotes."""
        raw = await cls._call_llm(prompt)
        if not raw:
            return None
        sql = cls._clean_sql_output(raw)
        if sql.upper() == "UNSUPPORTED":
            return None
        return cls.normalize_sql_columns(sql, columns)

    @classmethod
    def _generate_mock_sql(cls, table_name: str, question: str, columns: List[DatasetColumn]) -> str:
        """
        Rule-based SQL builder for typical queries.
        """
        q = question.lower()

        # Extract keywords
        numeric_cols = [c.column_name for c in columns if c.data_type == "NUMERIC"]
        cat_cols = [c.column_name for c in columns if c.data_type == "CATEGORICAL" or c.data_type == "TEXT"]
        date_cols = [c.column_name for c in columns if c.data_type == "DATETIME"]

        # Help identify specific columns from question
        target_num = None
        for col in numeric_cols:
            if col.replace('_', ' ') in q or col in q:
                target_num = col
                break
        if not target_num and numeric_cols:
            target_num = numeric_cols[0]

        target_cat = None
        for col in cat_cols:
            if col.replace('_', ' ') in q or col in q:
                target_cat = col
                break
        if not target_cat and cat_cols:
            target_cat = cat_cols[0]

        target_date = None
        for col in date_cols:
            if col.replace('_', ' ') in q or col in q:
                target_date = col
                break
        if not target_date and date_cols:
            target_date = date_cols[0]

        # Match intent keywords on WORD BOUNDARIES. Substring matching was buggy:
        # e.g. "country" contains "count", which made almost every question about a
        # country column resolve to a COUNT(*) query. Word boundaries fix that.
        def has(*words: str) -> bool:
            return any(re.search(r'\b' + re.escape(w) + r'\b', q) for w in words)

        is_avg = has('average', 'avg', 'mean')
        is_sum = has('sum', 'total', 'combined')

        # 1. Count query (grouped when a "... by <category>" is asked)
        if has('count', 'number of') or 'how many' in q:
            if target_cat and ' by ' in f' {q} ':
                return f'SELECT "{target_cat}", COUNT(*) as value FROM {table_name} GROUP BY "{target_cat}" ORDER BY value DESC LIMIT 50;'
            return f"SELECT COUNT(*) as count FROM {table_name};"

        # 2. Aggregation grouped by a category (e.g. "average revenue by department")
        if (is_avg or is_sum) and target_cat and target_num:
            agg = "AVG" if is_avg else "SUM"
            return f'SELECT "{target_cat}", {agg}("{target_num}") as value FROM {table_name} GROUP BY "{target_cat}" ORDER BY value DESC LIMIT 50;'

        # 2b. Aggregation over the whole column (e.g. "total revenue", "average price")
        if (is_avg or is_sum) and target_num:
            agg = "AVG" if is_avg else "SUM"
            return f'SELECT {agg}("{target_num}") as value FROM {table_name};'

        # 3. Trend by Date query (e.g. "sales trend by date")
        if has('trend', 'timeline') or 'over time' in q:
            if target_date and target_num:
                return f'SELECT "{target_date}", SUM("{target_num}") as value FROM {table_name} GROUP BY "{target_date}" ORDER BY "{target_date}" ASC LIMIT 100;'

        # 4. Highest / Lowest query (e.g. "which country has the highest population")
        if has('highest', 'maximum', 'max', 'top', 'largest', 'most', 'biggest') and target_num:
            return f'SELECT * FROM {table_name} ORDER BY "{target_num}" DESC LIMIT 10;'

        if has('lowest', 'minimum', 'min', 'smallest', 'least', 'bottom') and target_num:
            return f'SELECT * FROM {table_name} ORDER BY "{target_num}" ASC LIMIT 10;'

        # Default query
        return f"SELECT * FROM {table_name} LIMIT 50;"

    @classmethod
    async def explain_query_results(
        cls,
        question: str,
        sql: str,
        results: List[Dict[str, Any]],
        dataset_name: str
    ) -> str:
        """
        Generates a conversational explanation of SQL query results.
        Falls back to rule-based summary if Gemini is unconfigured.
        """
        results_str = json.dumps(results[:15], indent=2) # Keep tokens small

        if settings.AI_PROVIDER == "gemini" and settings.AI_API_KEY:
            try:
                system_prompt = f"""You are a helpful data analyst explaining statistics about a dataset named: {dataset_name}.
A user asked: "{question}"
You ran this SQL query: {sql}
The query returned these results (up to 15 rows shown):
{results_str}

Explain these results clearly and concisely to the user in a professional tone.
Provide bullet points if describing comparisons. Avoid referring directly to "the JSON data" or technical DB jargon; make it read like a business explanation.
"""
                async with httpx.AsyncClient() as client:
                    res = await client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{settings.AI_MODEL}:generateContent?key={settings.AI_API_KEY}",
                        json={
                            "contents": [
                                {
                                    "role": "user",
                                    "parts": [{"text": system_prompt}]
                                }
                            ]
                        },
                        timeout=15.0
                    )
                    if res.status_code == 200:
                        content = res.json()
                        explanation = content["candidates"][0]["content"]["parts"][0]["text"].strip()
                        return explanation
            except Exception as e:
                print(f"Gemini explain failed: {e}. Falling back to rule-based explanation.")

        # Fallback explanation generator
        return cls._generate_mock_explanation(question, results)

    @classmethod
    def _generate_mock_explanation(cls, question: str, results: List[Dict[str, Any]]) -> str:
        """
        Builds a robust descriptive summary text from result rows.
        """
        if not results:
            return "No matching records were found for your query. Please adjust your criteria."

        rows_count = len(results)

        # Analyze keys
        sample = results[0]
        keys = list(sample.keys())

        explanation = f"Based on the database results for '{question}', here are the findings:\n\n"

        # Handle count query
        if "count" in sample:
            count_val = sample["count"]
            return f"The dataset contains a total of **{count_val}** matching records."

        # Handle simple record search/agg
        if len(keys) == 2 and "value" in sample:
            label_col = [k for k in keys if k != "value"][0]
            explanation += f"We aggregated the values grouped by **{label_col}**:\n"
            for row in results[:8]:
                val = row["value"]
                # Formatter if float
                val_str = f"{val:.2f}" if isinstance(val, float) else str(val)
                explanation += f"- **{row[label_col]}**: {val_str}\n"

            if rows_count > 8:
                explanation += f"\n*(Showing top 8 of {rows_count} records)*"
            return explanation

        # General grid table list description
        explanation += f"We retrieved {rows_count} matching rows. Here is a summary of the top records:\n"
        for i, row in enumerate(results[:5]):
            details = ", ".join([f"{k}: **{v}**" for k, v in row.items() if k != 'id'])
            explanation += f"{i+1}. {details}\n"

        return explanation
