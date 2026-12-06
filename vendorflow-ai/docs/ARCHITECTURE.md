# VendorFlow AI Architecture

## High-level flow

```mermaid
flowchart TD
    R[Requester] --> UI[React + TypeScript UI]
    UI --> API[FastAPI]
    API --> DB[(SQLite / PostgreSQL)]
    API --> FS[Private local document storage]
    FS --> PARSE[PDF / TXT / CSV text parser]
    PARSE --> EA[Quote Extraction Agent]
    EA --> VA[Validation + Needs-review flag]
    VA --> PA[Procurement Policy Agent]
    PA --> CA[Vendor Comparison Agent]
    CA --> RA[Recommendation Agent]
    RA --> HUMAN[Human approval gate]
    HUMAN -->|Approved| PO[Draft PO generator]
    HUMAN -->|Rejected / changes| STOP[Stop / review]
    PA --> AUDIT[Audit trail]
    CA --> AUDIT
    HUMAN --> AUDIT
    PO --> AUDIT
```

## Agent boundaries

The policy, comparison and recommendation nodes are orchestrated as a LangGraph state graph. The backend includes a deterministic sequential fallback for lightweight environments where LangGraph has not been installed.

- **Quote Extraction Agent:** extracts labelled fields from a text-based quotation. Its output is untrusted until validated.
- **Procurement Policy Agent:** deterministic Python rules. It is not controlled by model output.
- **Vendor Comparison Agent:** deterministic weighted ranking over eligible quotes.
- **Recommendation Agent:** converts validated score facts into a concise explanation and risks. It must not change the numeric score.
- **Human approval gate:** a backend state check. Draft PO creation is rejected unless a human approval record exists and the request is approved.

## Data handling

Quotation files are stored in `UPLOAD_DIR`; database rows contain their file path and extracted values. For production, replace local disk with private object storage, add malware scanning, strict authorization, encryption, retention and secure download routes. Do not expose storage paths directly.

## Workflow states

```text
COLLECTING_QUOTES -> PENDING_APPROVAL -> APPROVED -> PO_DRAFTED
          |                 |                 |
          v                 v                 v
      NEEDS_REVIEW       REJECTED          DRAFT ONLY
```

`NEEDS_REVIEW` indicates failed policy checks or incomplete extraction. The starter requires the operator to fix the source data / add complete quotations and rerun analysis. It does not silently rank incomplete offers.
