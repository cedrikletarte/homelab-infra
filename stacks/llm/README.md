# llm — Ollama and Open WebUI

Local language models on the NVIDIA GPU, and a chat interface for them. Private Access only: Open WebUI is on `http://<LAN_IP>:3001`, with no Traefik route.

| Service | Role |
|---|---|
| `ollama` | Runs the models on the GPU. Not published: reached on the `llm` network as `http://ollama:11434` |
| `open-webui` | Chat interface. Users, chats and settings in the Shared Database (`open_webui`), uploaded documents and their embeddings in the `open-webui` volume. Web search through the SearXNG stack |

Open WebUI also joins the `proxy` network, for SearXNG only: it reaches it as `searxng-gluetun:<SEARXNG_PORT>`. SearXNG's LAN port answers the LAN and the host, but a request from a container on another Docker network times out (most likely Gluetun's firewall or routing, which keep everything but its own networks for the VPN). Open WebUI has no Traefik labels, so it gets no public route.

Needs the NVIDIA driver and nvidia-container-toolkit on the host, like Plex and Immich. On the new server, this stack belongs on the GPU VM.

## Sharing the GPU

The 2080 Ti has 11 GB of VRAM, shared with Plex (about 1 GB per transcode) and Immich machine learning (0.5 to 2 GB). About 7 GB stays for a model:

- 7B to 9B models, 4-bit or 5-bit quantized: fast, the comfortable size
- 12B to 14B, 4-bit: fits, but tight while Plex transcodes

Ollama keeps one model in memory at a time (`OLLAMA_MAX_LOADED_MODELS=1`) and unloads it after 5 minutes without a request (`OLLAMA_KEEP_ALIVE=5m`), which hands the VRAM back to Plex and Immich.

The context is 32k tokens (`OLLAMA_CONTEXT_LENGTH=32768`): Ollama's default of 4096 is too short for web search results or a pasted log. Its cost in VRAM depends on the model: about 1 GB on `qwen3.5:9b`, much more on a model that keeps the context on every layer. `docker exec ollama ollama ps` shows the context and whether the model still fits on the GPU.

Ollama compiles its CUDA kernels for the 2080 Ti the first time they are used, so the first long prompt reads about 10 times slower (about 250 instead of 2,400 tokens per second on `qwen3.5:9b`). The compiled kernels are kept in `OLLAMA_MODELS_PATH/cuda-cache` (`CUDA_CACHE_PATH`), not in the container, so they survive an update. A driver update empties that cache once.

Ollama answers one request at a time: a chat, the title Open WebUI generates after it, and a call from n8n wait for each other. A model that does not fit in the VRAM left runs partly on the CPU, much slower.

## Models

Pulled from the command line, or from Open WebUI (Admin Panel > Settings > Models):

```bash
docker exec ollama ollama pull <model>     # e.g. a 7B-9B model from https://ollama.com/library
docker exec ollama ollama list
docker exec ollama ollama ps               # loaded model, and how much of it is on the GPU
```

They are stored in `OLLAMA_MODELS_PATH`, outside the Docker volumes: the backup skips them, they are downloaded again after a reinstall.

## Using the API from another stack

Add the `llm` network to the service, as an external network, and call `http://ollama:11434` (Ollama API, or its OpenAI-compatible API under `/v1`). For n8n, in `stacks/management/docker-compose.yml`:

```yaml
    networks:
      - db_network
      - llm

networks:
  llm:
    external: true
```

## Setup

```bash
cp .env.exemple .env          # LAN address, models folder, secret key, database password
mkdir -p <OLLAMA_MODELS_PATH>
docker volume create open-webui
```

In the Shared Database, as `postgres` (`docker exec -it postgres psql -U postgres`):

```sql
CREATE ROLE open_webui LOGIN PASSWORD '<OPEN_WEBUI_DB_PASSWORD>';
CREATE DATABASE open_webui OWNER open_webui;
REVOKE CONNECT ON DATABASE open_webui FROM PUBLIC;
```

Start the stack once with `docker compose up -d`: the deploy script only applies stacks that already have running containers. Then open `http://<LAN_IP>:3001` and create the first account: it becomes the admin. Accounts created after it wait for the admin's approval.

The `ENABLE_*`, `WEB_SEARCH_*`, `SEARXNG_QUERY_URL` and `DEFAULT_USER_ROLE` variables only seed the settings on the first start: after that, Open WebUI keeps its settings in the database, and they are changed in its Admin Panel.
