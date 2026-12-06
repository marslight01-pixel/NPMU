FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
ENV NPMU_STORAGE_DIR=/data/uploads NPMU_MODEL_DIR=/data/models NPMU_DATABASE_URL=sqlite:////data/npmu.db
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
