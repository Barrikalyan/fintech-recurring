# Authentication Guide — Smart Fintech Agent

## Overview

- **Password hashing**: Argon2id (`argon2-cffi`), with automatic rehash on login when parameters change and dummy-hash verification on unknown emails to equalize response timing.
- **Access tokens**: Short-lived `HS256` JWTs (`PyJWT`) carrying `sub`, `type="access"`, `iat`, `exp`, and `jti`.
- **Refresh tokens**: Cryptographically random opaque strings (`secrets.token_urlsafe(48)`), stored **only** as SHA-256 hex digests in `refresh_tokens.token_hash` and delivered **only** in an `httpOnly` cookie named `refresh_token` (`path=/auth`).
- **Rotation & reuse detection**: `POST /auth/refresh` locks the token row with `SELECT ... FOR UPDATE`. Replaying an already-revoked token revokes **all** active refresh tokens for that user and logs `TOKEN_REUSE_DETECTED`.
- **Rate limiting**: In-memory sliding window (`auth_register`: 10/min/IP, `auth_login`: 5/min/IP, `auth_refresh`: 15/min/IP). **Per-process only** (for multi-worker deployments, back with Redis).
- **Unified error payload**: Every error response returns `{"detail": "...", "code": "SOME_CODE"}`.

---

## For Backend Teammates: Protecting Routes

Always inject the verified user via `Depends(get_current_user)` from `app.api.deps`. Never accept `user_id` from a request body or query parameter.

```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services.transaction_service import get_user_transactions

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("")
def list_subscriptions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    transactions = get_user_transactions(db, user_id=current_user.id)
    return {"user_id": str(current_user.id), "transaction_count": len(transactions)}
```

Missing, invalid, expired, or wrong-type tokens return `401 Unauthorized` with `WWW-Authenticate: Bearer`.

---

## For Frontend Developers (Axios + Cookie Refresh Pattern)

1. **Always send credentials** so the browser sends and accepts the `httpOnly` `refresh_token` cookie on `/auth/login`, `/auth/refresh`, and `/auth/logout`:
   ```javascript
   import axios from 'axios'

   export const apiClient = axios.create({
     baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
     withCredentials: true,
   })
   ```
2. **Keep the access token in memory** (React state / module variable — **not** `localStorage`) to protect against XSS token theft.
3. **Refresh once on `401` and retry**:
   ```javascript
   let accessToken = null

   apiClient.interceptors.request.use((config) => {
     if (accessToken) {
       config.headers.Authorization = `Bearer ${accessToken}`
     }
     return config
   })

   apiClient.interceptors.response.use(
     (res) => res,
     async (error) => {
       const original = error.config
       if (
         error.response?.status === 401 &&
         original &&
         !original._retry &&
         !original.url?.includes('/auth/login') &&
         !original.url?.includes('/auth/refresh')
       ) {
         original._retry = true
         const refreshRes = await apiClient.post('/auth/refresh')
         accessToken = refreshRes.data.access_token
         original.headers.Authorization = `Bearer ${accessToken}`
         return apiClient(original)
       }
       return Promise.reject(error)
     }
   )
   ```
4. **Cross-origin production deployment**: When frontend and backend are hosted on different domains over HTTPS, set:
   ```env
   COOKIE_SECURE=true
   COOKIE_SAMESITE=none
   CORS_ORIGINS=https://app.yourdomain.com
   ```

---

## Endpoint Reference

### 1. `POST /auth/register`

- **Request**:
  ```json
  {
    "name": "Aarav Sharma",
    "email": "Aarav@Example.com",
    "password": "StrongPassword123!"
  }
  ```
- **Response (`201 Created`)**:
  ```json
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "name": "Aarav Sharma",
    "email": "aarav@example.com",
    "created_at": "2026-12-19T06:30:00Z"
  }
  ```
- **Errors**: `409` (`EMAIL_ALREADY_EXISTS`), `422` (`VALIDATION_ERROR`), `429` (`RATE_LIMIT_EXCEEDED`).

### 2. `POST /auth/login`

- **Request**:
  ```json
  {
    "email": "aarav@example.com",
    "password": "StrongPassword123!"
  }
  ```
- **Response (`200 OK`)** + sets `Set-Cookie: refresh_token=<opaque>; HttpOnly; Path=/auth; SameSite=lax`:
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "token_type": "bearer",
    "expires_in": 900,
    "user": {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "name": "Aarav Sharma",
      "email": "aarav@example.com"
    }
  }
  ```
- **Errors**: `401` (`INVALID_CREDENTIALS` — identical for unknown email, wrong password, and inactive user), `429` (`RATE_LIMIT_EXCEEDED`).

### 3. `POST /auth/refresh`

- **Request**: Requires `refresh_token` `httpOnly` cookie (`withCredentials: true`). No JSON body.
- **Response (`200 OK`)** + rotates `Set-Cookie: refresh_token=<new_opaque>; HttpOnly; Path=/auth`:
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "token_type": "bearer",
    "expires_in": 900
  }
  ```
- **Errors**: `401` (`INVALID_REFRESH_TOKEN`, `REFRESH_TOKEN_EXPIRED`, or `TOKEN_REUSE_DETECTED`), `429` (`RATE_LIMIT_EXCEEDED`).

### 4. `POST /auth/logout`

- **Request**: Uses `refresh_token` cookie if present (idempotent).
- **Response (`204 No Content`)** + clears `refresh_token` cookie.

### 5. `GET /auth/me`

- **Headers**: `Authorization: Bearer <access_token>`
- **Response (`200 OK`)**:
  ```json
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "name": "Aarav Sharma",
    "email": "aarav@example.com",
    "created_at": "2026-12-19T06:30:00Z"
  }
  ```
- **Errors**: `401` (`NOT_AUTHENTICATED`, `INVALID_TOKEN`, `INVALID_TOKEN_TYPE`, `INACTIVE_OR_MISSING_USER`) with `WWW-Authenticate: Bearer`.
