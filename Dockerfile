# syntax=docker/dockerfile:1
FROM python:3.11-slim

WORKDIR /app

# Copy everything
COPY . .

# Expose application port
EXPOSE 8000

# Run server, binding to 0.0.0.0 so container networking works
CMD ["python", "server.py"]
