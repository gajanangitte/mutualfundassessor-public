# v2.3.0
FROM python:3.12-slim

WORKDIR /app

# Install system deps for lxml/scipy
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ libxml2-dev libxslt1-dev && \
    rm -rf /var/lib/apt/lists/*

# HF Spaces runs as user 1000
RUN useradd -m -u 1000 user
RUN mkdir -p /data && chown user:user /data

COPY --chown=user:user requirements.txt .
# Use --prefer-binary to avoid compiling from source (much faster)
RUN pip install --no-cache-dir --prefer-binary -r requirements.txt

COPY --chown=user:user . .

USER user

EXPOSE 7860

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
