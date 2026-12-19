FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && groupadd -g 10001 converseiq && useradd -u 10001 -g 10001 -M converseiq && mkdir /app/data && chown -R 10001:10001 /app
COPY --chown=10001:10001 converseiq ./converseiq
COPY --chown=10001:10001 examples ./examples
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn","converseiq.app:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log"]
