# Use FastAPI, React, and SQLite

The first version uses a Python 3.10 FastAPI backend, a React and TypeScript frontend built with Vite, and SQLite for local settings and cached data. This split keeps Danbooru and inference-provider credentials and integrations in the local backend, gives the interactive search and Tag List UI explicit client-side state, and avoids running a separate database service; dependency versions are pinned, and the built frontend is served by the local backend.
