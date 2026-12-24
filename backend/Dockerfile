FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
COPY backend/requirements.lock.txt .
# Windows-only packages in the lock file are not needed here.
RUN grep -viE "^(pywin32|colorama|win32)" requirements.lock.txt > linux.txt && pip install --no-cache-dir -r linux.txt
COPY backend/ .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
