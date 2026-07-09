FROM python:3.13-slim

WORKDIR /app

RUN adduser --disabled-password --gecos "" sandbox

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py runner.py ./

USER sandbox

EXPOSE 3001

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "3001"]
