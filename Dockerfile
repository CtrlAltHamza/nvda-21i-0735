FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/CtrlAltHamza/nvda-21i-0735"
WORKDIR /app
COPY requirements.api.txt requirements.service.txt ./
RUN pip install --no-cache-dir -r requirements.service.txt
COPY app.py train.py promote.py connect.html dashboard.html ./
COPY src ./src
COPY tests ./tests
COPY data/dvc-store/files/md5/42/b763422347afac23e5491c4f9b03a7 ./data/nvda.csv
COPY evidence/models ./evidence/models
COPY evidence/model-manifest.json ./evidence/model-manifest.json
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0"]
