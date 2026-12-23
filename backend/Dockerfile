FROM python:3.13-slim
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
COPY backend/evaluation/results.json evaluation/results.json
COPY data /srv/data
RUN useradd --create-home app && mkdir /memory && chown app /memory
USER app
ENV AFTERMATH_DB=/memory/aftermath.db
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
