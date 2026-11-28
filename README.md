<<<<<<< HEAD
# FileShare — File Sharing Management System

FileShare is a Flask-based file sharing application with secure accounts, per-user storage quotas, folders, previews, direct sharing, password-protected public links, expiration and revocation, download history, notifications, and an administrator area.

## Features

- Registration, login/logout, profile settings, password changes, and expiring password-reset links.
- User and administrator roles with server-side authorization.
- Responsive dashboard with storage usage, file counts, shares, downloads, and recent activity.
- Multi-file uploads with progress, type/signature validation, per-file limits, SHA-256 hashes, and storage quotas.
- File search, filters, folders, rename, move, preview, download, and deletion.
- Direct shares to registered users with view-only or download permission.
- Public links with optional passwords, expiration, revocation, and view/download permissions.
- Shared-with-me, shared-by-me, download history, notifications, and activity records.
- Admin user management, suspension/activation, file moderation, activity monitoring, and CSV reports.
- Dark, light, and system themes; mobile navigation and accessible form feedback.
- Security headers, CSRF protection, rate limiting, secure cookies, and CSV formula-injection protection.

## Technology

- Python 3.12+
- Flask 3.1, SQLAlchemy, Flask-Login, Flask-WTF, Flask-Limiter
- MySQL 8 for deployment; SQLite for local development and automated tests
- Pillow for image validation
- Jinja2 templates, responsive CSS, vanilla JavaScript
- Gunicorn and Docker Compose for production-style deployment

## Project layout

```text
app/                  Application factory, blueprints, models, forms, services
app/templates/        Server-rendered pages
app/static/           CSS and JavaScript
database/schema.sql   MySQL schema
 tests/               Automated test suite
 Dockerfile           Production application image
 docker-compose.yml   MySQL and Gunicorn services
 app.py               Development server entry point
 wsgi.py              Production entry point
 instance/            Local database and uploaded files
```

## Local development with SQLite

SQLite is the quickest way to run the application locally without installing MySQL.

### Windows PowerShell

```powershell
cd C:\Users\praise\FileShare
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
$env:SECRET_KEY = "local-development-secret-change-me"
$env:DATABASE_URL = "sqlite:///C:/Users/praise/FileShare/instance/fileshare.db"
python -m flask --app app init-db
python app.py
```

Open `http://127.0.0.1:5000/`.

The environment variables above apply only to the current terminal. Repeat them whenever starting a new terminal, or place development values in a local `.env` file. Do not use the development secret or SQLite database in production.

### macOS/Linux

```bash
cd FileShare
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
export SECRET_KEY="local-development-secret-change-me"
export DATABASE_URL="sqlite:///$PWD/instance/fileshare.db"
python -m flask --app app init-db
python app.py
```

## MySQL setup

1. Install and start MySQL 8.
2. Create the schema:

```bash
mysql -u root -p < database/schema.sql
```

3. Create an application database user and replace the example password:

```sql
CREATE USER 'fileshare'@'127.0.0.1' IDENTIFIED BY 'replace-with-a-strong-password';
GRANT ALL PRIVILEGES ON fileshare.* TO 'fileshare'@'127.0.0.1';
FLUSH PRIVILEGES;
```

4. Copy `.env.example` to `.env` and set `DATABASE_URL`:

```dotenv
SECRET_KEY=replace-with-a-long-random-secret
DATABASE_URL=mysql+pymysql://fileshare:replace-with-a-strong-password@127.0.0.1:3306/fileshare?charset=utf8mb4
UPLOAD_FOLDER=C:/FileShare/uploads
APP_ENV=development
```

5. Initialize and start:

```bash
python -m flask --app app init-db
python app.py
```

## Administrator account

Create an administrator interactively after initializing the database:

```bash
python -m flask --app app create-admin
```

The command prompts for an email address, display name, and password. Registration through the website always creates a normal user account.

## Configuration

Configuration is read from environment variables or `.env`. Important values include:

| Variable | Purpose | Default |
| --- | --- | --- |
| `SECRET_KEY` | Flask session and token signing key | Development-only fallback |
| `DATABASE_URL` | SQLAlchemy database URL | Local MySQL |
| `UPLOAD_FOLDER` | Directory outside `static` for uploaded files | `instance/uploads` |
| `MAX_FILE_SIZE_MB` | Maximum size per file | 50 |
| `MAX_CONTENT_LENGTH_MB` | Maximum total request size | 500 |
| `MAX_FILES_PER_UPLOAD` | Files accepted in one upload | 20 |
| `DEFAULT_STORAGE_QUOTA_MB` | New-user storage quota | 1024 |
| `APP_ENV` | `development` or `production` | development |
| `TRUSTED_HOSTS` | Comma-separated allowed hostnames | Required in production |
| `RATELIMIT_STORAGE_URI` | Rate-limit backend | `memory://` |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD` | SMTP password-reset delivery | Unconfigured |
| `MAIL_USE_TLS` | SMTP TLS setting | true |
| `MAIL_DEFAULT_SENDER` | Password-reset sender | `no-reply@localhost` |

If SMTP is not configured, development mode displays the reset URL in the browser. Configure real SMTP before production so reset links are delivered privately.

## Automated tests

Install the development dependencies and run the suite:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Run tests with coverage:

```bash
python -m pytest --cov=app --cov-report=term-missing
```

Tests use an isolated in-memory SQLite database and temporary upload directories. They do not require MySQL, Docker, or an SMTP server.

## Docker deployment

The Compose stack starts MySQL 8 and a Gunicorn application container. MySQL data and uploaded files use persistent named volumes.

Create a `.env` file in the project root with strong secrets:

```dotenv
SECRET_KEY=use-a-long-random-production-secret
MYSQL_PASSWORD=use-a-strong-database-password
MYSQL_ROOT_PASSWORD=use-a-different-strong-root-password
TRUSTED_HOSTS=fileshare.example.com
RATELIMIT_STORAGE_URI=redis://127.0.0.1:6379/0
MAIL_SERVER=smtp.example.com
MAIL_PORT=587
MAIL_USE_TLS=true
MAIL_USERNAME=no-reply@example.com
MAIL_PASSWORD=use-an-smtp-password
MAIL_DEFAULT_SENDER=FileShare <no-reply@example.com>
```

Build and start:

```bash
docker compose up --build -d
```

The site is exposed on port `8000`. Create an administrator inside the app container:

```bash
docker compose exec app python -m flask --app app create-admin
```

View logs and stop the stack:

```bash
docker compose logs -f app
docker compose down
```

`docker compose down -v` also deletes database and upload volumes; use it only when intentionally discarding data.

## Production checklist

- Use MySQL 8, Gunicorn, and a reverse proxy such as Nginx or Caddy.
- Terminate HTTPS at the reverse proxy and set `APP_ENV=production` and the correct `TRUSTED_HOSTS`.
- Generate a cryptographically random `SECRET_KEY`; never commit it.
- Configure SMTP with credentials supplied through environment variables or a secret manager.
- Use Redis for shared rate limiting when running multiple workers or containers.
- Keep `UPLOAD_FOLDER` on persistent storage and back it up together with the database.
- Restrict filesystem permissions so the application user can read/write uploads but other users cannot.
- Configure proxy request-size limits to match `MAX_CONTENT_LENGTH_MB`.
- Add malware scanning/quarantine for untrusted uploads before making files available.
- Monitor application logs, failed logins, disk usage, database health, and backup restoration.
- Keep Python, Flask, dependencies, and the operating system patched.

## Security behavior

- Passwords and public-link passwords are hashed; reset tokens are stored only as SHA-256 hashes.
- Uploads are stored outside the web server's static directory under randomized filenames.
- Upload validation checks extension, declared MIME type, file signatures, image structure, and size.
- Owner, recipient, administrator, link-password, expiration, revocation, and permission checks run on the server.
- Downloads use attachment headers; supported previews are sandboxed.
- Forms use CSRF tokens and rate limits apply to authentication and sharing operations.
- Public links should be treated as bearer links: share them only with intended recipients and revoke them when no longer needed.

## Troubleshooting

- **Port 5000 is already in use:** stop the other process or run `python app.py` after changing the port in `app.py`.
- **PowerShell blocks virtual-environment activation:** run `Set-ExecutionPolicy -Scope Process Bypass`, then activate the environment.
- **`Access denied` from MySQL:** verify the username, host, password, and grants in `DATABASE_URL`.
- **Production startup rejects the secret:** set a strong `SECRET_KEY` and at least one `TRUSTED_HOSTS` value.
- **Upload fails at the proxy:** align the reverse-proxy request limit with `MAX_CONTENT_LENGTH_MB`.
- **Reset email does not arrive:** check SMTP settings, sender verification, TLS, and spam filtering.
- **Uploaded file is missing after deployment:** verify `UPLOAD_FOLDER` is mounted persistently and writable by the application process.
=======
# Hydrogen template: Skeleton

Hydrogen is Shopify's stack for headless commerce. Hydrogen is designed to dovetail with [React Router](https://reactrouter.com/), Shopify's full stack web framework. This template contains a **minimal setup** of components, queries and tooling to get started with Hydrogen.

[![Deploy to Netlify](https://www.netlify.com/img/deploy/button.svg)](https://app.netlify.com/start/deploy?repository=https://github.com/netlify/hydrogen-template)

- [Check out Hydrogen docs](https://shopify.dev/custom-storefronts/hydrogen)
- [Get familiar with React Router](https://reactrouter.com/start/framework/routing)

## What's included

- Hydrogen 2026.1.0, powered by React Router 7 and Vite
- Shopify CLI
- Configured deployment to Netlify, with Server-Side Rendering (SSR) via [Netlify Edge
  Functions](https://docs.netlify.com/edge-functions/overview/)
- ESLint
- Prettier
- GraphQL generator
- TypeScript
- Minimal setup of components and routes

## Getting started

We highly recommend using this template to deploy a Hydrogen site to Netlify.

**Requirements:**

- Node.js version 22.0.0 or higher
- [Netlify CLI](https://docs.netlify.com/cli/get-started/) (for `npm run preview`)

[![Deploy to Netlify](https://www.netlify.com/img/deploy/button.svg)](https://app.netlify.com/start/deploy?repository=https://github.com/netlify/hydrogen-template)

To create a new project, either click the "Deploy to Netlify" button above, or run the following command:

```bash
npm create @shopify/hydrogen@latest -- --template https://github.com/netlify/hydrogen-template
```

Then follow the instructions in `.env` and you're ready to start developing.

## Local development

```bash
npm run dev
```

## Building for production

```bash
npm run build
```

## Preview production build locally

```bash
npm run preview
```

## FAQ and Troubleshooting

### How do I configure my Hydrogen session / storefront client / customer account client / cart handler?

See `app/lib/context.ts` and the Hydrogen documentation.

### How do I configure a real Shopify store in local dev?

See `.env` and
[these Shopify instructions](https://shopify.dev/docs/storefronts/headless/building-with-the-storefront-api/getting-started).

### I get a 500 error on the `/accounts` pages. How do I configure real Shopify customer accounts in local dev?

See [these Shopify instructions](https://shopify.dev/docs/storefronts/headless/building-with-the-customer-account-api/hydrogen).

### `shopify hydrogen preview` fails with `Cannot find module '@shopify/mini-oxygen'`

The `shopify hydrogen preview` command previews your site in a local
simulation of the Oxygen hosting platform. It therefore isn't compatible with a site intended to be
deployed to Netlify.

Instead, use the [Netlify CLI](https://docs.netlify.com/cli/get-started/) (e.g. `netlify serve`).
>>>>>>> f0fe197977f15a4941b3487b2849735f107e86a9
