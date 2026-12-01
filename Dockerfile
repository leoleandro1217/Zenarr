FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m zenarr && mkdir /config && chown zenarr /config
COPY app ./app
USER zenarr
ENV CONFIG_DIR=/config
EXPOSE 8095
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8095"]
