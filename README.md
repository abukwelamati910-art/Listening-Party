# Listening Party

A small full stack app for signing in with Spotify. The React client calls a Flask API, which handles Spotify OAuth and stores application users, linked Spotify accounts, and server side sessions in SQLite.

## Project layout

```text
client/       React and Vite frontend
server/       Flask API, Spotify OAuth, persistence, and tests
migrations/   Alembic database migrations
```

## Requirements

- Python 3.10 or newer
- Node.js 20 or newer and npm
- A Spotify Developer application for OAuth credentials

## Configure the API

From the repository root, create `server/.env` (or export the same variables in your shell):

```env
APP_ENV=development
SECRET_KEY=replace-with-a-long-random-secret
SPOTIFY_CLIENT_ID=your-spotify-client-id
SPOTIFY_CLIENT_SECRET=your-spotify-client-secret
SPOTIFY_REDIRECT_URI=http://localhost:5000/auth/spotify/callback
FRONTEND_URL=http://localhost:5173
```

In the Spotify Developer dashboard, add `http://localhost:5000/auth/spotify/callback` as a redirect URI. Keep real credentials in local environment files; `.env` files are ignored by Git.

The API uses SQLite by default. Its local database is created under Flask's instance directory. The app requires `VITE_API_BASE_URL` at client build or startup time.

## Run locally

In a terminal at the repository root, create and activate a Python virtual environment, then install API requirements and start Flask:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r server/requirements.txt
python -m server.app
```

In a second terminal, install and start the client:

```powershell
cd client
npm install
Copy-Item .env.example .env
npm run dev
```

Vite serves the client at `http://localhost:5173`. Set `VITE_API_BASE_URL=http://localhost:5000` in `client/.env` to connect it to the API. The API defaults to `http://localhost:5000`.

## Authentication endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/auth/spotify/login` | Begin Spotify OAuth sign in |
| `GET` | `/auth/spotify/callback` | Handle Spotify's OAuth redirect |
| `GET` | `/auth/me` | Return the current signed in user |
| `POST` | `/auth/logout` | End the current session |

## Tests and production settings

The API tests use pytest. From the repository root, run `python -m pytest server`.

For production, set `APP_ENV=production` and provide a stable `SECRET_KEY` with at least 32 characters, valid Spotify credentials and redirect URI, and the deployed frontend URL and origin. Production sessions use secure cookies by default. Configure HTTPS and ensure the frontend and API origins match the deployment.
