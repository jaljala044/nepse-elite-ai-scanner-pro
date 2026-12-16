FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
EXPOSE 8000
# Start under a private umask so any file created before app.main runs its
# own os.umask(0o077) (interpreter, preload, tooling) is still 0600/0700.
CMD ["sh", "-c", "umask 077; exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
