# API Contract

## Specification: SATIM Payment Anomaly Intelligence

Base URL in development: `http://localhost:8000/api` (proxied via frontend Vite dev server at `/api`).

---

### 1. System Health

#### `GET /api/health`

Checks the operational status of the backend API service and returns current timestamp information.

##### Request
- **Method:** `GET`
- **Path:** `/api/health`
- **Headers:** None required

##### Response (200 OK)
- **Content-Type:** `application/json`
- **Body Schema:**
  ```json
  {
    "status": "string",
    "data_as_of": "string (ISO 8601 timestamp)"
  }
  ```

##### Example Response
```json
{
  "status": "ok",
  "data_as_of": "2026-11-26T23:38:42+01:00"
}
```

---

### 2. Error Conventions

Standard HTTP status codes are used:
- `200 OK`: Request succeeded.
- `400 Bad Request`: Invalid payload or parameters.
- `404 Not Found`: Resource does not exist.
- `422 Unprocessable Entity`: Request validation failure.
- `500 Internal Server Error`: Unhandled server exception.
