FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends adb ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 agent \
 && mkdir -p /data && chown agent:agent /data
WORKDIR /app
COPY agent.py /app/agent.py
USER agent
VOLUME ["/data"]
ENTRYPOINT ["python", "/app/agent.py"]
CMD ["run"]
