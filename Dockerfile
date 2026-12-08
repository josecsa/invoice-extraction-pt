FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-por \
       fonts-dejavu-core fonts-liberation libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

ENV OMP_THREAD_LIMIT=1
EXPOSE 8000
CMD ["uvicorn", "invoicept.api:app", "--host", "0.0.0.0", "--port", "8000"]
