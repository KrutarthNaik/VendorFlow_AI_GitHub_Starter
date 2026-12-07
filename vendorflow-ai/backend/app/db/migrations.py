from sqlalchemy import inspect, or_, text
from sqlalchemy.orm import Session

from app.db import models
from app.db.database import engine


def normalize_supplier_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def migrate_supplier_profiles() -> None:
    with engine.begin() as connection:
        inspector = inspect(connection)
        additions = {
            "users": {
                "token_version": "INTEGER NOT NULL DEFAULT 0",
            },
            "purchase_requests": {
                "delivery_state": "VARCHAR(80)",
                "delivery_pincode": "VARCHAR(6)",
            },
            "quotes": {
                "extracted_text": "TEXT NOT NULL DEFAULT ''",
                "supplier_id": "INTEGER REFERENCES suppliers(id)",
                "vendor_id": "INTEGER REFERENCES suppliers(id)",
                "supplier_gstin": "VARCHAR(15)",
                "gst_type": "VARCHAR(16) NOT NULL DEFAULT 'UNSPECIFIED'",
                "subtotal_reported": "BOOLEAN NOT NULL DEFAULT FALSE",
                "tax_amount_reported": "BOOLEAN NOT NULL DEFAULT FALSE",
                "shipping_amount_reported": "BOOLEAN NOT NULL DEFAULT FALSE",
                "total_amount_reported": "BOOLEAN NOT NULL DEFAULT FALSE",
                "field_sources": "JSON NOT NULL DEFAULT '{}'",
                "source_document_checked": "BOOLEAN NOT NULL DEFAULT FALSE",
                "source_checked_by": "VARCHAR(120)",
                "source_checked_at": "TIMESTAMP",
            },
            "recommendations": {
                "is_stale": "BOOLEAN NOT NULL DEFAULT FALSE",
                "risk_findings": "JSON NOT NULL DEFAULT '[]'",
            },
            "supplier_performance": {
                "supplier_id": "INTEGER REFERENCES suppliers(id)",
            },
            "suppliers": {
                "address": "TEXT NOT NULL DEFAULT ''",
                "tax_identifier": "VARCHAR(32) NOT NULL DEFAULT ''",
                "category": "VARCHAR(80) NOT NULL DEFAULT 'General'",
                "is_active": "BOOLEAN NOT NULL DEFAULT TRUE",
            },
        }
        for table_name, columns_to_add in additions.items():
            if not inspector.has_table(table_name):
                continue
            existing_columns = {column["name"] for column in inspector.get_columns(table_name)}
            for column_name, declaration in columns_to_add.items():
                if column_name not in existing_columns:
                    connection.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {declaration}")
                    )

    with Session(engine) as session:
        profiles = {
            profile.normalized_name: profile
            for profile in session.query(models.Supplier).all()
        }

        def find_or_create(name: str) -> models.Supplier | None:
            cleaned_name = " ".join(name.split())
            normalized_name = normalize_supplier_name(cleaned_name)
            if not normalized_name:
                return None
            profile = profiles.get(normalized_name)
            if profile is None:
                profile = models.Supplier(name=cleaned_name, normalized_name=normalized_name)
                session.add(profile)
                session.flush()
                profiles[normalized_name] = profile
            return profile

        changed = False
        for quote in session.query(models.Quote).filter(or_(models.Quote.supplier_id.is_(None), models.Quote.vendor_id.is_(None))).all():
            supplier_id = quote.supplier_id or quote.vendor_id
            profile = session.query(models.Supplier).filter_by(id=supplier_id).first() if supplier_id else find_or_create(quote.vendor_name)
            if profile:
                quote.supplier_id = profile.id
                quote.vendor_id = profile.id
                changed = True
        for record in session.query(models.SupplierPerformance).filter(models.SupplierPerformance.supplier_id.is_(None)).all():
            profile = find_or_create(record.vendor_name)
            if profile:
                record.supplier_id = profile.id
                record.vendor_name = profile.name
                changed = True
        if changed:
            session.commit()
