FROM python:3.12-slim
WORKDIR /service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m sentinel && mkdir /data && chown sentinel /data
COPY cloud.py maintenance.py .
COPY assets assets
COPY templates/workspace.html templates/
USER sentinel
ENV BIND=0.0.0.0 SENTINEL_DB=/data/workspace.sqlite
VOLUME /data
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD ["python","-c","import os,urllib.request; req=urllib.request.Request('http://127.0.0.1:8765/ready',headers={'Host':os.getenv('SENTINEL_ORIGIN','http://127.0.0.1:8765').rstrip('/').split('//')[1]}); urllib.request.urlopen(req,timeout=3).close()"]
CMD ["python","cloud.py"]