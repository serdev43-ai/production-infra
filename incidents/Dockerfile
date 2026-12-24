FROM python:3.14-slim
RUN pip install --no-cache-dir "anthropic>=2.25,<3"
WORKDIR /app
COPY *.py ./
USER nobody
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "service.py"]
