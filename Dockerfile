FROM python:3.12-slim
WORKDIR /src
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/src PYTHONDONTWRITEBYTECODE=1
USER 10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
