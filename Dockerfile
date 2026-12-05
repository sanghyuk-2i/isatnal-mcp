FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir "mcp==2.3.0"
COPY rules.py guide.py guide.txt server.py ./
RUN python rules.py && python guide.py
EXPOSE 8000
USER nobody
CMD ["python", "server.py"]
