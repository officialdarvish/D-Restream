FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN groupadd -g 10001 panel && useradd -u 10001 -g panel -M panel && mkdir -p /data && chown panel:panel /data
COPY app.py .
COPY templates/ templates/
USER panel
EXPOSE 8080
CMD ["python", "-u", "app.py"]
