FROM python:3.12-alpine

WORKDIR /app

RUN apk add --no-cache docker-cli

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8066

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8066"]
