# API Quick Reference

Base URL: `http://localhost:8000/api/v1`

## Create a purchase request

`POST /purchase-requests`

```json
{
  "title": "20 Business Laptops",
  "description": "16GB RAM, 512GB SSD",
  "category": "IT Equipment",
  "quantity": 20,
  "unit": "laptops",
  "budget_amount": 1350000,
  "currency": "INR",
  "required_by": "2026-12-15"
}
```

## Upload quotation

`POST /purchase-requests/{id}/quotes` as multipart form data:

- `vendor_name`: vendor display name
- `file`: `.pdf`, `.txt` or `.csv`

The initial parser expects labels such as `SUBTOTAL: 100000`, `TAX: 18000`, `TOTAL: 118000`, `DELIVERY: 10 days`, `WARRANTY: 24 months`, `SPECIFICATION MATCH: 90%`.

## Analyze

`POST /purchase-requests/{id}/analyze`

Returns policy check results, eligible vendor ranking, score breakdown, explanation and risks.

## Approve or reject

`POST /purchase-requests/{id}/approval`

```json
{"decision":"APPROVED","approver":"manager@example.test","comment":"Reviewed the comparison."}
```

Allowed decisions: `APPROVED`, `REJECTED`, `CHANGES_REQUESTED`.

## Generate a draft purchase order

`POST /purchase-requests/{id}/purchase-order`

The server returns `409` until the request has a passing analysis and approval record. The resulting PO is always a draft and is not sent to the vendor.
