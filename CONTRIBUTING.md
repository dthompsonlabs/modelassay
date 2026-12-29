# Run it from source

You need [uv](https://docs.astral.sh/uv/), [Node.js 24](https://nodejs.org) and [pnpm](https://pnpm.io).

```sh
git clone https://github.com/dthompsonlabs/modelassay.git
cd modelassay
pnpm --dir web install
pnpm --dir web build
uv run modelassay
```

To connect a cloud provider or change where results are saved, copy `.env.example` to `.env`. Git ignores that file.

## Checks

Run these before opening a pull request. GitHub runs the same ones.

```sh
uv run ruff check .
uv run mypy
uv run pytest --cov
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web e2e
```

The browser tests need `pnpm --dir web exec playwright install chromium` once.

While you work on the interface, run `uv run modelassay --no-browser` in one terminal and `pnpm --dir web dev` in another, then open `http://127.0.0.1:4500`.

## Changing tasks

Edit [`scripts/build_dataset.py`](scripts/build_dataset.py). A published version never changes, so raise `VERSION` and write a new file.
