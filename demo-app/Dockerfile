FROM python:3.14-slim
RUN pip install --no-cache-dir "psycopg[binary]==3.*"
COPY app.py /app.py
USER nobody
ENV PYTHONUNBUFFERED=1
CMD ["python", "/app.py", "web"]
