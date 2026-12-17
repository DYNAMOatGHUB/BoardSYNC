# backend-core

> **Status: Planned**

This module will be the central API server and data layer for BoardSYNC.

Until it exists, `client/edge-apk/edge_server.py` serves the Android app (auth, uploads, reports) and
keeps its sessions in a JSON file, and each pipeline keeps its jobs in memory.

## Planned Features
- REST API (FastAPI or Django)
- PostgreSQL database for lecture metadata and transcripts
- User authentication and role management (educator / student)
- Job queue for pipeline execution (Celery + Redis)
- File storage integration (S3 or local)
