FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY slack_agent_bot ./slack_agent_bot
RUN useradd --create-home bot && mkdir -p /app/data && chown -R bot /app/data
USER bot

VOLUME /app/data
CMD ["python", "-m", "slack_agent_bot"]
