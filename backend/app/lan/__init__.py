"""Local-network (LAN) server control: start/stop a second uvicorn
listener serving the same FastAPI app on 0.0.0.0, plus device/session
listing. Opt-in only, admin-only, never internet forwarding."""
