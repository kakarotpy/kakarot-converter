FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV KAKAROT_DATA_DIR=/app/var PORT=8000
RUN useradd --create-home --uid 10001 appuser && mkdir -p /app/var && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["gunicorn","-w","1","--threads","4","-b","0.0.0.0:8000","run:app"]
