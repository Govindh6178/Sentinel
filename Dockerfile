FROM python:3.12-slim
WORKDIR /service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m sentinel && mkdir /data && chown sentinel /data
COPY cloud.py .
COPY assets assets
COPY templates/workspace.html templates/
USER sentinel
ENV BIND=0.0.0.0 SENTINEL_DB=/data/workspace.sqlite
VOLUME /data
EXPOSE 8765
CMD ["python","cloud.py"]