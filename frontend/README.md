# Frontend

The dev server runs at `http://localhost:5173/marcedit-next/` and proxies API
requests to the local Flask API on port 8503.

## Local development

From the repository root, create the API virtual environment and install its
dependencies from `requirements-api.txt`:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-api.txt
```

Then start the API in one terminal:

```sh
MARCEDIT_WEB_DATA_ROOT="$(mktemp -d /tmp/marcedit-web-data.XXXXXX)" \
MARCEDIT_WEB_PUBLIC_URL=http://localhost:5173/marcedit-next/ \
MARCEDIT_WEB_DEV_USER=cataloger@example.invalid \
MARCEDIT_WEB_PORT=8503 \
.venv/bin/python -m marcedit_web.api
```

The temporary data root is an absolute, writable directory. The synthetic
`.invalid` identity is for local development only. The public URL uses the
browser's dev-server origin so the API's Origin check accepts later changes.

In a second terminal, run:

```sh
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173/marcedit-next/`.

## Build for Flask

Run `npm run build` from this directory. Vite writes the prefixed app and its
hashed assets to `frontend/dist/`; Flask serves that build under
`/marcedit-next/`.
