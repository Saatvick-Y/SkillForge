FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY fetch-agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home skillforge && chown skillforge /app
COPY --chown=skillforge:skillforge fetch-agent/*.py fetch-agent/PROFILE.md ./
USER skillforge
CMD ["python", "agent.py"]
