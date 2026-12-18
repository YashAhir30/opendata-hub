import os
import json
import io
import zipfile
import pandas as pd
from typing import List, Dict, Any
from sqlalchemy import text
from sqlalchemy.orm import Session

# ReportLab imports for PDF generation
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from app.database.session import engine
from app.models.dataset import Dataset, DatasetColumn, CleaningReport
from app.models.query import Insight, Export
from app.services.storage import StorageService

class ExportService:
    @classmethod
    def generate_excel(cls, db: Session, dataset_id: int, user_id: int) -> str:
        """
        Creates a multi-sheet Excel file:
        Sheet 1 -> Raw Data
        Sheet 2 -> Columns Metadata
        Sheet 3 -> Descriptive Stats
        Sheet 4 -> Automated Insights
        Saves it to storage and returns the path identifier.
        """
        dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not dataset:
            raise ValueError("Dataset not found")

        table_name = f"dataset_{dataset_id}"

        # 1. Sheet 1: Data
        with engine.connect() as conn:
            query = f"SELECT * FROM data.{table_name} LIMIT 20000;" # Cap to avoid out-of-memory
            df_data = pd.read_sql(query, conn)
            # Remove database internal ID index if present
            if 'id' in df_data.columns:
                df_data = df_data.drop(columns=['id'])

        # 2. Sheet 2: Metadata (Columns list)
        cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()
        metadata_list = []
        for c in cols:
            metadata_list.append({
                "Column Name": c.column_name,
                "Original Name": c.original_column_name,
                "Data Type": c.data_type,
                "Is Nullable": c.nullable,
                "Unique Count": c.unique_count,
                "Missing Count": c.missing_count,
                "Min Value": c.min_value,
                "Max Value": c.max_value
            })
        df_meta = pd.DataFrame(metadata_list)

        # 3. Sheet 3: Statistics
        stats_list = []
        for c in cols:
            if c.data_type == "NUMERIC":
                stats_list.append({
                    "Column Name": c.column_name,
                    "Mean": c.mean_value,
                    "Std Dev": c.std_value,
                    "Min": c.min_value,
                    "Max": c.max_value
                })
        df_stats = pd.DataFrame(stats_list)

        # 4. Sheet 4: Insights
        insights = db.query(Insight).filter(Insight.dataset_id == dataset_id).all()
        insight_list = [{"Type": ins.insight_type, "Text": ins.insight_text, "Date": ins.created_at.strftime('%Y-%m-%d')} for ins in insights]
        df_insights = pd.DataFrame(insight_list if insight_list else [{"Message": "No automated insights available"}])

        # Write excel to in-memory bytes buffer
        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
            df_data.to_excel(writer, sheet_name="Data", index=False)
            df_meta.to_excel(writer, sheet_name="Metadata", index=False)
            if not df_stats.empty:
                df_stats.to_excel(writer, sheet_name="Statistics", index=False)
            df_insights.to_excel(writer, sheet_name="Insights", index=False)

        excel_bytes = excel_buffer.getvalue()

        # Upload
        dest_path = f"exports/{user_id}/{dataset_id}/excel/{dataset.name.replace(' ', '_')}_report.xlsx"
        stored_path = StorageService.upload_file(excel_bytes, dest_path)
        return stored_path

    @classmethod
    def generate_pdf(cls, db: Session, dataset_id: int, user_id: int) -> str:
        """
        Generates an aesthetic PDF report summarizing the dataset's columns,
        cleaning results, statistics, and AI insights.
        """
        dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not dataset:
            raise ValueError("Dataset not found")

        cols = db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset_id).all()
        report = db.query(CleaningReport).filter(CleaningReport.dataset_id == dataset_id).first()
        insights = db.query(Insight).filter(Insight.dataset_id == dataset_id).all()

        # Build PDF Document Flowables
        pdf_buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            pdf_buffer,
            pagesize=letter,
            rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40
        )

        styles = getSampleStyleSheet()

        # Custom styles for dark slate/purple theme
        title_style = ParagraphStyle(
            name="TitleStyle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=24,
            textColor=colors.HexColor("#3F1B85"), # Purple accent
            spaceAfter=20
        )

        h1_style = ParagraphStyle(
            name="H1Style",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=16,
            textColor=colors.HexColor("#1A202C"), # Slate
            spaceBefore=15,
            spaceAfter=10
        )

        body_style = ParagraphStyle(
            name="BodyStyle",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=10,
            textColor=colors.HexColor("#2D3748"),
            leading=14
        )

        story = []

        # Title Page
        story.append(Paragraph("OpenData Hub Analytics Report", title_style))
        story.append(Paragraph(f"<b>Dataset:</b> {dataset.name}", body_style))
        story.append(Paragraph(f"<b>Description:</b> {dataset.description or 'No description provided.'}", body_style))
        story.append(Paragraph(f"<b>License:</b> {dataset.license or 'N/A'}", body_style))
        story.append(Paragraph(f"<b>Ingestion Date:</b> {dataset.created_at.strftime('%Y-%m-%d %H:%M:%S')}", body_style))
        story.append(Spacer(1, 20))

        # Ingestion Quality overview
        story.append(Paragraph("1. Data Cleaning & Quality Overview", h1_style))
        if report:
            cleaning_data = [
                ["Metric", "Value"],
                ["Original Rows Count", str(report.original_rows)],
                ["Duplicate Rows Removed", str(report.duplicate_rows)],
                ["Missing Fields Detected", str(report.missing_values)],
                ["Data Quality Score", f"{dataset.data_quality_score}/100"],
                ["Final Rows Loaded", str(report.final_rows)]
            ]
            t = Table(cleaning_data, colWidths=[200, 150])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (1,0), colors.HexColor("#3F1B85")),
                ('TEXTCOLOR', (0,0), (1,0), colors.whitesmoke),
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('BOTTOMPADDING', (0,0), (-1,0), 6),
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('BACKGROUND', (0,1), (-1,-1), colors.HexColor("#F7FAFC")),
            ]))
            story.append(t)
        else:
            story.append(Paragraph("Quality overview is currently unavailable.", body_style))

        story.append(Spacer(1, 20))

        # Column Attributes List
        story.append(Paragraph("2. Column Attributes Metadata", h1_style))
        col_table_data = [["Column Name", "Type", "Nulls Detected", "Uniques"]]
        for col in cols[:15]: # Show top 15 columns max to fit pages gracefully
            col_table_data.append([
                col.column_name,
                col.data_type,
                str(col.missing_count),
                str(col.unique_count)
            ])

        t_cols = Table(col_table_data, colWidths=[150, 100, 100, 100])
        t_cols.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#1A202C")),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('BOTTOMPADDING', (0,0), (-1,0), 6),
            ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
            ('BACKGROUND', (0,1), (-1,-1), colors.HexColor("#F7FAFC")),
        ]))
        story.append(t_cols)

        if len(cols) > 15:
            story.append(Spacer(1, 5))
            story.append(Paragraph(f"<i>* Showing top 15 of {len(cols)} total columns.</i>", body_style))

        story.append(PageBreak())

        # Insights list
        story.append(Paragraph("3. Automated Insights", h1_style))
        if insights:
            for ins in insights:
                bullet_text = f"<b>[{ins.insight_type}]</b> {ins.insight_text}"
                story.append(Paragraph(bullet_text, body_style))
                story.append(Spacer(1, 6))
        else:
            story.append(Paragraph("No automated insights available for this dataset.", body_style))

        # Build Document
        doc.build(story)
        pdf_bytes = pdf_buffer.getvalue()

        # Upload
        dest_path = f"exports/{user_id}/{dataset_id}/pdf/{dataset.name.replace(' ', '_')}_report.pdf"
        stored_path = StorageService.upload_file(pdf_bytes, dest_path)
        return stored_path

    @classmethod
    def generate_zip_package(cls, db: Session, dataset_id: int, user_id: int) -> str:
        """
        Bundles Excel Report, PDF Report, and Metadata JSON into a ZIP file.
        Saves to storage.
        """
        dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not dataset:
            raise ValueError("Dataset not found")

        # 1. Make sure PDF & Excel reports are generated
        pdf_path = cls.generate_pdf(db, dataset_id, user_id)
        excel_path = cls.generate_excel(db, dataset_id, user_id)

        # Retrieve bytes
        pdf_bytes = StorageService.download_file(pdf_path)
        excel_bytes = StorageService.download_file(excel_path)

        # 2. Build Metadata JSON info
        meta_info = {
            "dataset_name": dataset.name,
            "description": dataset.description,
            "row_count": dataset.row_count,
            "column_count": dataset.column_count,
            "quality_score": dataset.data_quality_score,
            "exported_at": pd.Timestamp.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')
        }
        meta_json_str = json.dumps(meta_info, indent=4)

        # 3. Create ZIP archive in memory
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            # Add Excel
            zip_file.writestr(f"{dataset.name.replace(' ', '_')}_dataset.xlsx", excel_bytes)
            # Add PDF
            zip_file.writestr(f"{dataset.name.replace(' ', '_')}_summary_report.pdf", pdf_bytes)
            # Add metadata
            zip_file.writestr("metadata.json", meta_json_str)

        zip_bytes = zip_buffer.getvalue()

        # Upload ZIP
        dest_path = f"exports/{user_id}/{dataset_id}/zip/{dataset.name.replace(' ', '_')}_package.zip"
        stored_path = StorageService.upload_file(zip_bytes, dest_path)
        return stored_path
