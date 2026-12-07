FROM python:3.12-slim
RUN pip install --no-cache-dir workspace-mcp==2.8.0
EXPOSE 8001
CMD ["workspace-mcp", "--single-user", "--transport", "streamable-http", "--permissions", "gmail:readonly+drafts+send", "calendar:full", "contacts:readonly"]
