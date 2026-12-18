# Fog Mode staging Secrets Manager configuration

No secret values are stored in this repository. Create these secrets in AWS Secrets Manager in `ap-south-1`.

## Secret 1: `fogmode/staging/internal-hmac-secret`

Read by: Lambda and the EC2 backend.

JSON shape:

```json
{
  "hmac_secret": "<32 or more random characters>"
}
```

Required fields:
- `hmac_secret`: shared HMAC secret used by `/api/v1/internal/monitoring/run` and `/api/v1/internal/notifications/delivery`.

The same value is injected into the backend as `INTERNAL_HMAC_SECRET`.

## Secret 2: `fogmode/staging/backend-app`

Read by: EC2 instance role only. Lambda must not have access.

JSON shape:

```json
{
  "auth_secret_key": "<48 or more random characters>",
  "database_url": "postgresql+psycopg://fogmode_app:<password>@<rds-endpoint>:5432/fogmode_staging?sslmode=require",
  "railradar_api_key": ""
}
```

Required fields:
- `auth_secret_key`: JWT signing secret. Must be at least 32 characters; use 48 or more.
- `database_url`: SQLAlchemy URL for RDS PostgreSQL. Must include `sslmode=require`.
- `railradar_api_key`: empty string for initial staging. Live RailRadar use requires separate approval.

## Deployment handling

1. Generate values with a password manager or `openssl rand -base64 48`.
2. Create the secrets in Secrets Manager.
3. At deploy time, fetch both secrets on EC2 using the instance role.
4. Write the merged non-secret and secret values to a root-only file with mode `0600`.
5. Pass the file to Docker Compose through `env_file`.
6. Do not print secret values in logs, shell history, or error responses.
7. After rotating `hmac_secret`, force a Lambda cold start and update the backend at the same time.