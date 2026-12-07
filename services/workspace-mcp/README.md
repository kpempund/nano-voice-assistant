# workspace-mcp

Google Workspace MCP server (`workspace-mcp` 2.8.0) giving the agent Gmail, Calendar and Contacts tools over streamable HTTP at `http://127.0.0.1:8001/mcp`.

## Start

The root compose command starts the full stack (`livekit`, `asr`, `workspace-mcp`, `agent`, `api`):

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d
```

To start only `workspace-mcp`:

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d workspace-mcp
```

Requires `secrets/google_client_secret.json` (OAuth client) and `USER_GOOGLE_EMAIL` in `.env`.

## One-time consent

The first tool call returns a consent URL. Open it in a browser and approve. The redirect goes to `http://localhost:8001/oauth2callback`.

Credentials are stored in the `google-creds` Docker volume (`/root/.google_workspace_mcp` in the container), so they survive restarts.

## Security

Single-user mode has no authentication. The port must never be published beyond `127.0.0.1` (keep the `127.0.0.1:8001:8001` mapping).

## GCP consent screen

Set the OAuth consent screen publishing status to **In production**. In *Testing*, refresh tokens expire after 7 days.
