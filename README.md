# MusicKG v2 — Musical Connections & Hybrid GraphRAG

An interactive Knowledge Graph platform for discovering musical influences (`INSPIRED_BY`) and collaborations (`COLLABORATED_WITH`), powered by **Neo4j 5**, **LangGraph**, **DeepSeek**, **FastEmbed**, **FastAPI**, and **React + ForceGraph2D**.

## Architecture

- **Entity Resolution & Hybrid Extraction (`backend/app/agents/enrichment.py`)**:
  - Resolves canonical artist identities against a local 101k+ Spotify catalog (`backend/artists.csv`) with live Spotify API fallback.
  - Combines structured **Wikidata** (`P737` *influenced by* + exact English Wikipedia sitelink) with targeted **Wikipedia** section extraction (*Musical style*, *Influences*, *Artistry*, *Collaborations*).
  - Uses **DeepSeek** structured JSON output to extract relationships grounded with factual `evidence` quotes and confidence scores.
  - Generates 384-dim multilingual embeddings (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` via `fastembed`) stored directly in **Neo4j 5 Vector Index**.
- **Hybrid GraphRAG Copilot (`backend/app/agents/graphrag.py`)**:
  - Routes queries across Vector + Graph neighborhood expansion (`vibe_discovery`), `shortestPath` / shared-connection queries (`path_or_overlap`), and validated read-only Cypher (`cypher_qa`).
  - Streams answers via **SSE** and synchronizes live subgraph highlighting on the frontend canvas.
- **Interactive Canvas (`frontend/src/components/ForceGraphCanvas.tsx`)**:
  - Circular artist avatars, directional `INSPIRED_BY` particle flows, incremental node expansion without layout jitter, Spotify Embed player, 6 Degrees Path Finder, and Dark/Light theme toggle.

## Quickstart (Local)

### 1. Backend
```bash
cd backend
cp .env.example .env   # Fill Neo4j, Spotify, and DeepSeek keys
pip install -r requirements.txt

# Seed catalog nodes and enrich top artists
python -m app.scripts.seed_and_enrich --catalog-limit 15000 --enrich-limit 50

# Start FastAPI
uvicorn app.main:app --reload
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

### 3. Docker Compose (Optional)
```bash
docker compose up --build
```
