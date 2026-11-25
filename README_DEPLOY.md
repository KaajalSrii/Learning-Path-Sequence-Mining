# Deployment notes
The Dockerfile and docker-compose.yml were written but NOT built in the development sandbox. Verify them on your machine.

## Local (no paid services)
Follow README.md. SQLite and local file storage are used; nothing external is required.

## Docker
1. `copy .env.example .env` and set `LPS_SECRET_KEY` (and optionally `GEMINI_API_KEY`).
2. Put OULAD CSVs in `data/raw/oulad/` and run the research step: `docker compose --profile tools run --rm research`.
3. `docker compose up --build web` then open http://localhost:8000.
4. `docker compose run --rm web python manage.py create-admin --email you@example.com`.

## Cloud platforms
* Build command: `pip install -r requirements.txt`. Start command: `gunicorn "app:create_app()"` (Linux).
* Set `LPS_ENV=production`, `LPS_SECRET_KEY`, `LPS_COOKIE_SECURE=1` (HTTPS), optional `GEMINI_API_KEY`.
* Persistent storage: mount a volume at `LPS_INSTANCE_DIR` (SQLite file and uploads). SQLite suits a single instance;
  for several instances replace it with a server database and move uploads to object storage by implementing the two methods of
  `app/storage.py: LocalStorage`.
* Research outputs: generate `outputs/research` once and deploy the folder with the application (it is read-only).
* Migrations: SQL files in `app/migrations/` are applied automatically at start-up and are idempotent.
* No deployment has been performed or verified by the author of this package.
