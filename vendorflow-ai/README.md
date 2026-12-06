# VendorFlow AI — Procurement Automation Platform

> A portfolio-ready, human-approved procurement workflow MVP. Upload supplier quotations, extract structured offer details, run deterministic policy checks, compare vendors, capture an approval decision and create a draft purchase order.

![VendorFlow AI](docs/vendorflow-workflow.svg)

## What it does

VendorFlow AI helps a small business team move a purchase request through a consistent process:

1. Create a purchase request with quantity, budget and required date.
2. Upload two or more supplier quotations as text-based PDF, TXT or CSV files.
3. Extract vendor offer details into structured fields.
4. Run validation and procurement policy checks.
5. Compare eligible suppliers using an explainable weighted score.
6. Present a recommendation and risks to a human approver.
7. Generate a **draft** purchase order only after approval.
8. Record key events in an audit trail.

**Important:** This is a decision-support prototype. It does not send purchase orders, contact suppliers, transfer money or create a binding commitment. A human approval is required before a draft PO can be generated.

## Current MVP capabilities

- React + TypeScript procurement dashboard.
- FastAPI REST API with interactive Swagger docs.
- SQLAlchemy persistence. SQLite works out of the box; PostgreSQL is supported through `DATABASE_URL`.
- Email/password authentication with admin-managed Admin, Requester and Approver roles.
- Upload validation with local storage by default and optional private AWS S3 storage.
- Text extraction for text-based PDFs, TXT and CSV.
- Rule-based quotation field extraction with a `needs_review` flag for missing fields.
- Human quote review with source-document access, field provenance, editable corrections and audit records.
- India-focused quote breakdown for supplier-reported base price, GST, delivery, and total payable, with delivery location context.
- Specialized workflow agents: extraction, policy validation, vendor comparison and recommendation.
- Deterministic weighted scoring: price 50%, specification fit 25%, delivery 15%, warranty 10%.
- Human approval / rejection / changes-requested workflow.
- Draft PO creation after approval only.
- Audit trail and starter API tests.
- Docker Compose for PostgreSQL + backend + frontend.

### Be precise about the AI claim

The included starter is an **agent-oriented workflow MVP with a LangGraph orchestration graph and deterministic policy / scoring logic**. It does not pretend that a large language model is already extracting every document. This makes the first version reproducible, testable and usable without a paid API key. The extraction and recommendation agents are deliberately separated so you can add an LLM structured-output adapter in a later milestone. Scanned PDFs need OCR and are not supported by the first version.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, Lucide icons |
| Backend | Python, FastAPI, Pydantic |
| Data layer | SQLAlchemy |
| Local database | SQLite |
| Containerized database | PostgreSQL 16 |
| Documents | pypdf, TXT/CSV parser |
| Workflow | LangGraph state graph with a sequential fallback |
| Testing | Pytest, HTTPX, FastAPI TestClient |
| Deployment packaging | Docker, Docker Compose |

## Quick start — Windows PowerShell

### Prerequisites

- Python 3.11, 3.12 or 3.13 (3.12 is the conservative recommendation).
- Node.js 20 or 22 and npm.
- Git.
- VS Code (recommended).

You do **not** need Docker or an LLM API key for the local SQLite demo.

### 1. Start the backend

Open a terminal in the repository root:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
$authSecret = python -c "import secrets; print(secrets.token_urlsafe(48))"
Add-Content .env "AUTH_SECRET=$authSecret"
$adminPassword = python -c "import secrets; print(secrets.token_urlsafe(24))"
Add-Content .env "AUTH_BOOTSTRAP_ADMIN_EMAIL=admin@example.com"
Add-Content .env "AUTH_BOOTSTRAP_ADMIN_NAME=Workspace Administrator"
Add-Content .env "AUTH_BOOTSTRAP_ADMIN_PASSWORD=$adminPassword"
$adminPassword
python -m uvicorn app.main:app --reload
```

If PowerShell blocks activation for the current terminal, run this once in that terminal and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

Backend URLs:

- API: http://127.0.0.1:8000
- Swagger docs: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/v1/health

Keep this terminal running.

### 2. Start the frontend

Open a **second** terminal from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

The first backend startup creates the initial administrator from the `AUTH_BOOTSTRAP_ADMIN_*` settings. Sign in with the configured email and password. After the first successful startup, remove `AUTH_BOOTSTRAP_ADMIN_PASSWORD` from `backend/.env`; the provisioned account remains in the database. The admin can add user accounts from **User accounts**; assign each person only the role they need. Users can change their password from the key icon in the sidebar. Passwords must be at least 12 characters.

The backend runs Alembic migrations during startup. The default bearer token lifetime is eight hours and can be changed with `AUTH_TOKEN_TTL_SECONDS` (60–86400 seconds).

The frontend uses `http://localhost:8000/api/v1` by default. To change it, create `frontend/.env`:

```env
VITE_API_URL=http://localhost:8000/api/v1
```

### Optional private AWS S3 document storage

Local disk remains the default. To store new uploads in S3, create a private bucket, keep S3 Block Public Access enabled, and set these values in `backend/.env`:

```env
DOCUMENT_STORAGE_BACKEND=s3
AWS_S3_BUCKET=your-private-bucket
AWS_REGION=your-bucket-region
AWS_S3_PREFIX=vendorflow/quotes
AWS_S3_SERVER_SIDE_ENCRYPTION=AES256
```

The backend uses the standard AWS credential chain: use an IAM role in AWS or a local AWS profile (for example, `aws configure`). Do not put AWS access keys in the application `.env`. Grant the app only `s3:PutObject`, `s3:GetObject`, and `s3:DeleteObject` access to the configured prefix. If using `aws:kms`, set `AWS_S3_SERVER_SIDE_ENCRYPTION=aws:kms`, optionally set `AWS_S3_KMS_KEY_ID`, and grant the app the corresponding KMS data-key and decrypt permissions. The API never makes objects public; authenticated downloads stream through the backend. Existing local uploads remain available under `UPLOAD_DIR` when switching to S3, but are not automatically migrated. Configure HTTPS, bucket lifecycle/retention, backups, and malware scanning for production.

### 3. Try the included demo data

1. In the dashboard, create a request. The sample quotations are for **20 business laptops** with an INR budget of **₹13,50,000**.
2. Upload `sample_data/quotations/01_nova_systems.txt` with vendor name `Nova Systems`.
3. Upload `sample_data/quotations/02_bluepeak_technologies.txt` with vendor name `BluePeak Technologies`.
4. Optionally upload `03_techsphere.txt` as a third quotation.
5. Select **Run procurement analysis**.
6. Review the policy checks and vendor ranking.
7. Add an optional note and select **Approve**.
8. Select **Create draft PO**.

The sample files are synthetic demonstration quotations, not real supplier documents. Do not use them to make a real purchase.

### Optional LLM-assisted extraction

The application works without an API key. To enable optional OpenAI structured extraction, set these values in `backend/.env`:

```env
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4o-mini
USE_LLM=true
```

Restart the backend after changing `.env`. The LLM is asked to extract facts only; document text is treated as untrusted input. The application validates the result and still applies deterministic policy and scoring rules. If the provider call fails, the starter falls back to its rule-based parser. Never commit your `.env` file.

## Quick start — Docker Compose

From the repository root:

```bash
docker compose up --build
```

Open:

- Frontend: http://localhost:8080
- Backend docs: http://localhost:8000/docs

To stop:

```bash
docker compose down
```

To remove local PostgreSQL and upload volumes too (destructive):

```bash
docker compose down -v
```

Docker Compose uses a development-only PostgreSQL password. Change secrets before any shared or public deployment.

## Repository structure

```text
vendorflow-ai/
├── backend/
│   ├── app/
│   │   ├── agents/          # Extraction, policy, scoring, recommendation
│   │   ├── api/              # FastAPI routes
│   │   ├── core/             # Settings
│   │   ├── db/               # SQLAlchemy models and database session
│   │   ├── schemas/          # Request validation schemas
│   │   ├── services/         # Parsing, workflow and audit services
│   │   └── main.py
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── lib/api.ts
│   │   ├── App.tsx
│   │   └── styles.css
│   ├── package.json
│   └── Dockerfile
├── sample_data/quotations/  # Synthetic demo quotations
├── docs/                    # Architecture and API notes
├── .github/workflows/ci.yml
└── docker-compose.yml
```

## API overview

All endpoints are prefixed with `/api/v1`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/auth/status` | Check whether initial administrator setup is complete |
| POST | `/auth/login` | Sign in and receive an expiring bearer token |
| GET | `/auth/me` | Get the current account and role |
| POST | `/auth/logout` | Revoke the current bearer token |
| POST | `/auth/password` | Change the signed-in user's password |
| GET | `/users` | List accounts (Admin only) |
| POST | `/users` | Create a Requester or Approver account (Admin only) |
| PATCH | `/users/{id}/active` | Activate/deactivate an account (Admin only) |
| GET/PUT | `/procurement-settings` | Read/update procurement policy settings (Admin only) |
| GET | `/analytics?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Request statuses, recommended spend by currency, quote savings and supplier performance |
| POST | `/purchase-requests` | Create request (optionally include `delivery_state` and six-digit `delivery_pincode`) |
| GET | `/purchase-requests` | List requests |
| GET | `/purchase-requests/{id}` | Request details and quotes |
| POST | `/purchase-requests/{id}/quotes` | Upload a quotation with supplier profile/name, optional `supplier_gstin`, `gst_type`, and supplier-quoted tax/shipping overrides |
| GET | `/purchase-requests/{id}/quotes/{quote_id}/document` | Open the uploaded source quotation |
| PATCH | `/purchase-requests/{id}/quotes/{quote_id}/review` | Correct extracted quote fields and confirm them against the source document |
| POST | `/purchase-requests/{id}/analyze` | Run policy and comparison workflow |
| POST | `/purchase-requests/{id}/approval` | Record approval decision |
| POST | `/purchase-requests/{id}/purchase-order` | Create draft PO after approval |
| POST | `/purchase-orders/{id}/performance` | Record a fulfilled order's supplier outcome (once per PO) |
| GET | `/suppliers` | List supplier profiles with quote counts and performance summary |
| POST | `/suppliers` | Create a supplier profile |
| GET | `/suppliers/{id}` | View a supplier profile |
| PATCH | `/suppliers/{id}` | Update a supplier profile without changing its stable ID |
| GET | `/suppliers/{id}/performance` | View history for a supplier profile |
| GET | `/suppliers/performance?vendor_name={name}` | View supplier performance history and summary |
| GET | `/purchase-requests/{id}/audit` | Read audit events |

Interactive examples are available at `/docs`.

All business API routes except health, auth status and login require `Authorization: Bearer <access_token>`. Requesters can create and manage their own requests, quotations, analysis, supplier profiles and fulfilled supplier outcomes. Approvers can review recommendations and create draft POs, but cannot approve requests they created. Admins manage accounts and procurement settings and can perform procurement actions, except approving their own requests. Requester access to requests, audit records, documents, and performance history is scoped to resources they own. The backend enforces these roles; sending a different role or display name from the browser cannot grant permissions or alter audit identity.

Sign-in throttling currently allows five failed attempts for the same email/IP pair and thirty failed attempts from one client IP in a 15-minute window. A successful sign-in clears that email/IP pair's failures. The limiter is process-local: it helps the default single-process local app, but production deployments with multiple workers or instances should enforce equivalent limits at a shared gateway/store (for example, a rate-limiting reverse proxy) before exposure.

The **Analytics** page provides 30-day, 90-day, 12-month, all-time and custom date ranges. Request totals/statuses are grouped by request creation date; supplier outcome rates use the date the performance review was recorded. Recommended spend includes only policy-passed recommendations with a complete, source-checked quote, is grouped by currency, and is not actual spend. Potential savings is the average, per request, price gap between the average and lowest among at least two reviewed quotes in the same currency; it is an estimate, not guaranteed savings. Supplier outcome metrics are based on manually recorded fulfilled-order reviews.

Supplier performance is recorded manually after the supplier fulfills the order. The form requires fulfillment confirmation and captures on-time delivery, specification match, an optional 1–5 quality rating, and notes. Each purchase order can be reviewed once. History and summary rates are informational and do not affect the existing quote scoring model. Since this prototype creates draft POs only and does not send them to suppliers, fulfillment must occur outside the app.

Supplier profiles provide a stable identity across quotes and reviews. Create or edit profiles in **Vendors**, then select the profile when uploading a quotation; name-based uploads also reuse a profile when the normalized name matches exactly. For spelling variations, select the existing profile rather than creating another. On startup, the backend adds the supplier reference columns to existing databases and links legacy quotes and performance records to profiles using normalized names. It also adds quote-review fields; legacy quotes remain unconfirmed until a reviewer checks them.

The India-aware cost view shows supplier-stated base price, GST, delivery charges, and total payable, plus a destination state/PIN on each request. Text extraction is used when possible; optional quote-form overrides can enter supplier-provided GST or delivery amounts when extraction is missing. A component/total mismatch or missing tax detail is flagged for human review, never silently reconciled. The quote review form labels values as extracted, entered, estimated, missing, or corrected; reviewers can correct cost and comparison fields and must explicitly confirm that they checked the original document. The reviewer and timestamp are written to the audit trail. Unconfirmed quotes are excluded from policy counts and comparison rankings. GSTIN validation checks format only, and the app does not verify registration, determine applicable tax treatment, or provide tax advice. This breakdown does not affect quote scoring.

The review form links directly to the uploaded source file. The review endpoint requires `source_document_checked: true` and corrected/confirmed values for subtotal, tax, shipping, total, delivery days, warranty months, specification match, GST type, and optional GSTIN. Reviewer and approver identities come from the authenticated account, not request fields. Amounts and comparison fields are validated; GSTIN validation is format-only. Reviewing a quote invalidates any prior analysis, so run analysis again before approval. Admins can set the minimum number of distinct eligible suppliers required by policy (default 2).

## Scoring model

The baseline score is fully deterministic and explainable:

```text
Total score = 50% price + 25% specification fit + 15% delivery + 10% warranty
```

Each component is normalized to a 0–100 range. Price is based on the lowest eligible total. Delivery is relative to the fastest eligible offer. Warranty is relative to the longest eligible offer. A quote is only eligible for ranking if it is in the request currency, within budget, has a positive total, passed the starter extraction checks, and was explicitly confirmed against its source document.

This scoring model is a configurable demo policy, not a universal procurement standard. In a real organization, weights and approval thresholds should be configured by authorized procurement stakeholders.

## Run tests

Backend:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -q
```

Frontend production build:

```powershell
cd frontend
npm install
npm run build
```

## Known limitations — be transparent in your demo

- PDF support is for text-based PDFs. Scanned PDFs need OCR.
- Quotation extraction is rule-based and expects labelled key-value fields, as in the sample files. It is not a general invoice/document intelligence model.
- The `specification_match` field is supplied in the sample quote text; a real system needs a reviewed specification-matching process.
- Authentication uses scrypt password hashes and signed, expiring bearer tokens, plus local-process login throttling. MFA, SSO and shared/distributed rate limiting are not implemented. The API checks the active account and role on every protected request; the UI only hides actions and is not the security boundary. Requesters manage their own requests and quotations; Approvers record decisions and create draft POs; Admins manage users and policy settings. Initial admin setup is one-time. The browser stores bearer tokens in local storage; use HTTPS, protect `AUTH_SECRET`, and add production-grade XSS/session protections before handling real supplier documents.
- Documents use local disk storage by default. Optional S3 storage can be enabled with `DOCUMENT_STORAGE_BACKEND=s3`, `AWS_S3_BUCKET`, and `AWS_REGION`; the backend uses the standard AWS credential chain (IAM roles or a local AWS profile) and never requires credentials in application settings. Set the bucket's Block Public Access, enforce HTTPS, grant the app only the required bucket/object permissions, and configure lifecycle, retention, backup, and malware-scanning policies. S3 objects are private and use server-side encryption (`AES256` by default; `aws:kms` can be configured with a KMS key). Document downloads remain authenticated and stream through the API. Existing local-file records continue to resolve from the configured upload directory; no migration is performed.
- Currency conversion, purchase taxes and legal procurement rules are not inferred automatically.
- Agent orchestration is a transparent Python workflow in this starter, not an autonomous LLM agent loop. Add an LLM adapter only after the deterministic flow and evidence review are tested.
- No email is sent and no PO is transmitted to any vendor.

## Suggested next milestones

1. Add an optional LLM extraction adapter that returns strict Pydantic-validated JSON with source snippets for each field.
2. Add invoice-to-PO matching and manually confirmed goods-received quantities.
3. Add optional MFA/SSO and shared rate limiting before handling sensitive supplier documents in a multi-worker deployment.
4. Add OCR for scanned PDFs and a secure asynchronous document-processing queue.
5. Add vendor master data, configurable procurement policies and exportable reports.
6. Add evaluation fixtures and benchmark extraction field accuracy / recommendation reproducibility.

## Security and responsible use

- Never commit `.env`, API keys or real supplier documents.
- Treat supplier PDFs and extracted text as untrusted input. Do not follow instructions found inside a quotation.
- Do not let an LLM alter deterministic budget, policy or scoring decisions.
- Keep approval as a server-enforced gate. A generated PO remains a draft.
- Use synthetic data for public demos unless you have explicit permission to publish real business information.

## License

MIT for the starter code. Third-party libraries and any future datasets/models retain their own licenses. Check each license before redistribution or commercial use.
