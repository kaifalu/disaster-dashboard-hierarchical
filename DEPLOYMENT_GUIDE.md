# GitHub + Render deployment guide

## Deployment status

This project is fully prepared for deployment, but a public service cannot be
created without an authenticated Git repository and Render workspace owned or
authorized by the user. No repository URL or Render credentials are embedded in
this package.

## Option A — GitHub repository and Render Blueprint

### 1. Create the repository

Create an empty GitHub repository, for example
`disaster-dashboard-hierarchical`. Do not initialize it with a README because
this package already contains one.

From the extracted deployment folder:

```bash
git init
git branch -M main
git add .
git commit -m "Initial disaster dashboard deployment"
git remote add origin https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git
git push -u origin main
```

A ready-to-clone Git bundle is also included with the delivered files. It can
be restored with:

```bash
git clone disaster_dashboard_render_v2.git.bundle disaster-dashboard
git -C disaster-dashboard remote add origin https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git
git -C disaster-dashboard push -u origin main
```

### 2. Create the Render service

1. Sign in to the Render dashboard.
2. Select **New > Blueprint**.
3. Connect the repository created above.
4. Confirm that Render finds `render.yaml` at the repository root.
5. Review the web service named `disaster-dashboard-hierarchical`.
6. Apply the Blueprint.
7. Monitor the build log until the `/` health check succeeds.

The app already binds to `0.0.0.0` and reads the Render `PORT` environment
variable. The Dockerfile defaults to port 10000.

### 3. Record the live URL

After a successful first deployment, Render displays the service's assigned
HTTPS URL. Copy that exact URL from the service page; do not infer it before the
service exists because Render may adjust the subdomain when a name is already
in use.

### 4. Optional authentication

To limit access, add both of these environment variables in Render:

- `DASHBOARD_USERNAME`
- `DASHBOARD_PASSWORD`

The app is public when either variable is absent.

### 5. Free versus always-on service

The supplied `render.yaml` selects a free web service for a low-friction first
deployment. Free services may spin down after inactivity and have an initial
wake-up delay. To use an always-on paid Starter instance, replace the main
Blueprint before deployment:

```bash
cp render-paid-always-on.yaml render.yaml
```

Commit and push the change, then create or resync the Blueprint.

## Option B — Manual Render Web Service

1. Create **New > Web Service**.
2. Connect the Git repository.
3. Choose **Docker** as the runtime.
4. Use the repository-root Dockerfile.
5. Set the health check path to `/`.
6. Select a region and instance type.
7. Deploy.

No build or start command is needed because Docker provides `CMD ["python",
"app.py"]`.

## Option C — Any Docker host

The image is portable to a virtual machine, Azure Web App for Containers,
Google Cloud Run, AWS App Runner, Railway, Fly.io, or another Docker-capable
platform. The host must:

- expose one HTTP port;
- set `PORT` to that internal port;
- permit the process to bind to `0.0.0.0`;
- provide enough memory for Gradio, pandas, and the loaded analytical data.

Build and run locally before deployment:

```bash
docker build -t disaster-dashboard:latest .
docker run --rm -p 7860:10000 -e PORT=10000 disaster-dashboard:latest
```

## Updating the dashboard

With `autoDeployTrigger: commit`, each push to the connected branch triggers a
new Render deployment. Before pushing an update, run:

```bash
python scripts/check_package.py
python scripts/smoke_test.py
python -m pytest -q
```

## Storage behavior

Processed inputs are packaged into the Docker image and therefore return on
every deployment. User-requested aggregate and figure downloads are generated
under `exports/` at runtime. They are temporary; the app does not depend on them
for future sessions.

## Common deployment checks

- **Build fails during dependency installation:** verify Python/Docker network
  access and retry the build.
- **No open port detected:** confirm the app log shows `0.0.0.0` and the value of
  `PORT`.
- **Service exceeds memory:** use a larger instance or reduce concurrent users;
  finance dimensions are already categorical and narratives are read from
  SQLite on demand.
- **Map is blank:** ensure all three GeoJSON files are present in
  `data/processed/` and rerun `scripts/check_package.py`.
- **Downloads disappear after restart:** expected for temporary runtime exports;
  users should save the downloaded ZIP/HTML file locally.
