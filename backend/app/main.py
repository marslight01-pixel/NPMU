from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from types import SimpleNamespace
from io import BytesIO

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.responses import JSONResponse
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from scipy.stats import kurtosis, skew
from scipy.fft import rfft, rfftfreq
from sklearn.ensemble import GradientBoostingClassifier, IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GroupShuffleSplit, StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.neighbors import KNeighborsClassifier
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, func, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

logging.basicConfig(level=os.getenv("NPMU_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("npmu")
BASE = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("NPMU_STORAGE_DIR", str(BASE / "data" / "uploads"))).resolve()
MODELS = Path(os.getenv("NPMU_MODEL_DIR", str(BASE / "data" / "models"))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
MODELS.mkdir(parents=True, exist_ok=True)
DB_URL = os.getenv("NPMU_DATABASE_URL", f"sqlite:///{(BASE / 'data' / 'npmu.db').as_posix()}")
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {}, pool_pre_ping=True)
Session = sessionmaker(bind=engine, expire_on_commit=False)

ALIASES = {
    "time": ("time", "timestamp", "time(s)", "seconds", "t"),
    "x": ("x", "x acceleration", "x(m/s2)", "x(m/s²)", "accel x", "ax"),
    "y": ("y", "y acceleration", "y(m/s2)", "y(m/s²)", "accel y", "ay"),
    "z": ("z", "z acceleration", "z(m/s2)", "z(m/s²)", "accel z", "az"),
    "magnitude": ("vibration", "vibration magnitude", "magnitude", "magnitude(m/s²)", "vib magnitude"),
    "temperature": ("temperature", "temp", "temperature(°c)", "temperature(c)"),
    "label": ("condition", "label", "fault", "class", "state"),
}


class BaseModelDB(DeclarativeBase): pass


class Parameter(BaseModelDB):
    __tablename__ = "parameters"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class User(BaseModelDB):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class FaultClass(BaseModelDB):
    __tablename__ = "fault_classes"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    parameter_id: Mapped[str] = mapped_column(ForeignKey("parameters.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")


class Machine(BaseModelDB):
    __tablename__ = "machines"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(160), index=True)
    category: Mapped[str] = mapped_column(String(120), default="")
    manufacturer: Mapped[str] = mapped_column(String(160), default="")
    model: Mapped[str] = mapped_column(String(160), default="")
    machine_type: Mapped[str] = mapped_column(String(120), default="")
    axes: Mapped[int] = mapped_column(Integer, default=3)
    sensor_type: Mapped[str] = mapped_column(String(120), default="")
    mounting_location: Mapped[str] = mapped_column(String(200), default="")
    sampling_frequency_hz: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_rpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_load: Mapped[str] = mapped_column(String(120), default="")
    temperature_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    profile_status: Mapped[str] = mapped_column(String(40), default="needs_reference_recordings")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class MachineReference(BaseModelDB):
    __tablename__ = "machine_references"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    storage_path: Mapped[str] = mapped_column(Text)
    features_json: Mapped[str] = mapped_column(Text)
    sample_rate_hz: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Dataset(BaseModelDB):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    parameter_id: Mapped[str] = mapped_column(ForeignKey("parameters.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    path: Mapped[str] = mapped_column(Text)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, default=0)
    columns_json: Mapped[str] = mapped_column(Text, default="[]")
    labelled: Mapped[bool] = mapped_column(Boolean, default=False)
    label_override: Mapped[str] = mapped_column(String(120), default="")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class DatasetRecording(BaseModelDB):
    __tablename__ = "dataset_recordings"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    worksheet: Mapped[str] = mapped_column(String(160), default="")
    fault_class_id: Mapped[str | None] = mapped_column(ForeignKey("fault_classes.id"), nullable=True, index=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")


class ExtractedFeature(BaseModelDB):
    __tablename__ = "extracted_features"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    recording_id: Mapped[str] = mapped_column(ForeignKey("dataset_recordings.id", ondelete="CASCADE"), index=True)
    extractor_version: Mapped[str] = mapped_column(String(40), default="1")
    values_json: Mapped[str] = mapped_column(Text)


class TrainingJob(BaseModelDB):
    __tablename__ = "training_jobs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    parameter_id: Mapped[str] = mapped_column(ForeignKey("parameters.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="completed")
    message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class ModelVersion(BaseModelDB):
    __tablename__ = "model_versions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    parameter_id: Mapped[str] = mapped_column(ForeignKey("parameters.id"), index=True)
    algorithm: Mapped[str] = mapped_column(String(80))
    path: Mapped[str] = mapped_column(Text)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    dataset_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Report(BaseModelDB):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    prediction_id: Mapped[str] = mapped_column(ForeignKey("predictions.id"), index=True)
    path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AppSetting(BaseModelDB):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Prediction(BaseModelDB):
    __tablename__ = "predictions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    parameter_id: Mapped[str] = mapped_column(ForeignKey("parameters.id"), index=True)
    machine_id: Mapped[str | None] = mapped_column(ForeignKey("machines.id"), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    label: Mapped[str] = mapped_column(String(120))
    rejected: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    features_json: Mapped[str] = mapped_column(Text, default="{}")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    model_version: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class UnknownRecording(BaseModelDB):
    __tablename__ = "unknown_recordings"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_path: Mapped[str] = mapped_column(Text)
    features_json: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    best_machine_id: Mapped[str | None] = mapped_column(ForeignKey("machines.id"), nullable=True, index=True)
    similarity_distance: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_fault_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="needs_review", index=True)
    administrator_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


BaseModelDB.metadata.create_all(engine)
for table_name,column_name,ddl in (("datasets","label_override","VARCHAR(120) NOT NULL DEFAULT ''"),("predictions","metadata_json","TEXT NOT NULL DEFAULT '{}'"),("predictions","machine_id","VARCHAR NULL")):
    if column_name not in {c["name"] for c in inspect(engine).get_columns(table_name)}:
        with engine.begin() as connection: connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl}"))
with Session.begin() as s:
    if not s.scalar(select(Parameter).where(Parameter.name == "Lubrication")):
        s.add(Parameter(name="Lubrication", description="Lubrication condition from vibration measurements", enabled=True))


app = FastAPI(title="NPMU Predictive Engine Intelligence API", version="1.0.0", description="Backend for vibration dataset management and condition analysis")
origins = [x.strip() for x in os.getenv("NPMU_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5500").split(",") if x.strip()]


@app.middleware("http")
async def api_key_guard(request, call_next):
    expected = os.getenv("NPMU_API_KEY", "")
    protected_api_request = request.url.path.startswith("/api/") and request.url.path != "/api/health" and request.method != "OPTIONS"
    if os.getenv("NPMU_REQUIRE_API_KEY", "false").lower() == "true" and protected_api_request:
        supplied = request.headers.get("authorization", "")
        if not expected or not hmac.compare_digest(supplied, f"Bearer {expected}"):
            return JSONResponse(status_code=401, content={"detail": "Authentication required."})
    return await call_next(request)


# Register CORS after the API-key middleware so it wraps that middleware and
# adds CORS headers to authentication failures as well as normal responses.
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Content-Type", "Authorization"])


class ParameterIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str = ""


class StatusIn(BaseModel): enabled: bool


class MachineIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    category: str = ""
    manufacturer: str = ""
    model: str = ""
    machine_type: str = ""
    axes: int = Field(default=3, ge=1, le=12)
    sensor_type: str = ""
    mounting_location: str = ""
    sampling_frequency_hz: float | None = Field(default=None, gt=0)
    operating_rpm: float | None = Field(default=None, gt=0)
    operating_load: str = ""
    temperature_min: float | None = None
    temperature_max: float | None = None


class MachineStatusIn(BaseModel): enabled: bool


class UnknownReviewIn(BaseModel):
    status: str = Field(pattern="^(needs_review|approved|rejected)$")
    machine_id: str | None = None
    verified_fault_label: str | None = None
    administrator_notes: str = ""


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", Path(name).name)[:180] or "upload"


def normalize_col(col: Any) -> str:
    return re.sub(r"[^a-z0-9²°]+", " ", str(col).lower().replace("²", "2").replace("°", " deg ")).strip()


def read_frames(content: bytes, name: str) -> list[pd.DataFrame]:
    ext = Path(name).suffix.lower()
    try:
        if ext == ".csv": return [pd.read_csv(io.BytesIO(content))]
        if ext == ".tsv": return [pd.read_csv(io.BytesIO(content), sep="\t")]
        if ext in (".txt",): return [pd.read_csv(io.BytesIO(content), sep=None, engine="python")]
        if ext in (".xlsx", ".xls"): return list(pd.read_excel(io.BytesIO(content), sheet_name=None).values())
    except Exception as exc:
        raise HTTPException(422, "The file could not be parsed. Check that it is a valid, non-empty data file.") from exc
    raise HTTPException(415, "Unsupported file type. Upload CSV, XLSX, XLS, TXT, or TSV.")


def canonicalize(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    mapping: dict[str, str] = {}
    normalized = {normalize_col(c): str(c) for c in frame.columns}
    for key, aliases in ALIASES.items():
        for alias in aliases:
            candidate = normalize_col(alias)
            match = next((orig for norm, orig in normalized.items() if norm == candidate or candidate in norm), None)
            if match:
                mapping[key] = match; break
    out = pd.DataFrame(index=frame.index)
    for key, col in mapping.items(): out[key] = frame[col]
    original_time = mapping.get("time", "")
    norm_time = normalize_col(original_time)
    time_in_seconds = any(token in norm_time for token in ("seconds", "time s", "time sec")) and "ms" not in norm_time
    if "time" in out and "ms" in norm_time:
        out["time"] = pd.to_numeric(out["time"], errors="coerce") / 1000.0
        time_in_seconds = True
    out.attrs["time_in_seconds"] = time_in_seconds
    return out, mapping


def process(content: bytes, name: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    frames = read_frames(content, name)
    errors, accepted = [], []
    all_mappings = []
    for sheet_no, frame in enumerate(frames):
        if frame.empty: continue
        canonical, mapping = canonicalize(frame)
        all_mappings.append({"sheet": sheet_no, "columns": mapping, "time_in_seconds": bool(canonical.attrs.get("time_in_seconds", False))})
        if not {"x", "y", "z"}.issubset(canonical.columns):
            errors.append(f"Worksheet {sheet_no + 1}: X, Y and Z acceleration columns were not found."); continue
        canonical["x"] = pd.to_numeric(canonical["x"], errors="coerce")
        canonical["y"] = pd.to_numeric(canonical["y"], errors="coerce")
        canonical["z"] = pd.to_numeric(canonical["z"], errors="coerce")
        for col in ("time", "temperature", "magnitude"):
            if col in canonical: canonical[col] = pd.to_numeric(canonical[col], errors="coerce")
        if "label" in canonical: canonical["label"] = canonical["label"].astype("string").str.strip()
        accepted.append(canonical)
    if not accepted: raise HTTPException(422, "No worksheet contains usable X, Y and Z vibration data. " + " ".join(errors))
    data = pd.concat(accepted, ignore_index=True)
    relevant_time_units=[m["time_in_seconds"] for m in all_mappings if m.get("columns", {}).get("time")]
    data.attrs["time_in_seconds"]=bool(relevant_time_units and all(relevant_time_units))
    raw_count = len(data)
    missing_values = {str(k):int(v) for k,v in data.isna().sum().items() if int(v)>0}
    duplicate_rows = int(data.duplicated().sum())
    data = data.dropna(subset=["x", "y", "z"]).drop_duplicates().reset_index(drop=True)
    if data.empty: raise HTTPException(422, "The file has no valid numeric vibration rows.")
    if len(data) < 32: raise HTTPException(422, "At least 32 valid samples are required for a usable vibration recording.")
    if max(float(data[a].std(ddof=0)) for a in ("x", "y", "z")) < 1e-12:
        raise HTTPException(422, "The vibration axes are constant; the file may contain a disconnected or invalid sensor signal.")
    summary = {"rows": raw_count, "valid_rows": len(data), "rejected_rows": raw_count-len(data), "duplicate_rows": duplicate_rows, "missing_values_by_column": missing_values, "labelled": bool("label" in data and data["label"].notna().any()), "column_mappings": all_mappings, "warnings": errors}
    schemas={tuple(sorted(k for k in m.get("columns",{}) if k!="label")) for m in all_mappings if m.get("columns")}
    if len(schemas)>1: summary["warnings"].append("Worksheets have inconsistent sensor column structures; review each worksheet mapping before training.")
    clipped=[]
    for axis in ("x","y","z"):
        values=data[axis].to_numpy(dtype=float)
        if len(values)>0 and max(float(np.mean(values==values.max())),float(np.mean(values==values.min())))>=0.05:
            clipped.append(axis.upper())
    if clipped: summary["warnings"].append(f"Possible clipping or sensor saturation on axis/axes: {', '.join(clipped)}. Verify sensor range and raw signal.")
    if "time" in data and not data.attrs.get("time_in_seconds", False):
        summary["warnings"].append("Time values lack a recognised seconds unit; sample rate and duration were not inferred.")
    if "time" in data and data.attrs.get("time_in_seconds", False):
        t = data["time"].to_numpy(dtype=float)
        dt = np.diff(t)
        if len(dt) and np.any(dt <= 0):
            summary["warnings"].append("Time values are not strictly increasing; sampling frequency and duration were not inferred.")
        elif len(dt):
            cv = float(np.std(dt) / max(np.mean(dt), 1e-12))
            summary["sampling_frequency_hz"] = float(1 / np.mean(dt)) if cv <= 0.05 else None
            summary["duration_seconds"] = float(t[-1] - t[0])
            if cv > 0.05: summary["warnings"].append("Sample intervals vary by more than 5%; frequency-domain values are reported in cycles/sample only.")
    return data, summary


def features(data: pd.DataFrame) -> dict[str, float]:
    axes = [data[a].to_numpy(dtype=float) for a in ("x", "y", "z")]
    mag = data["magnitude"].to_numpy(dtype=float) if "magnitude" in data else np.sqrt(sum(a*a for a in axes))
    n = len(mag)
    output: dict[str, float] = {"sample_count": float(n)}
    for name, sig in zip(("x", "y", "z", "magnitude"), [*axes, mag]):
        rms = float(np.sqrt(np.mean(sig**2)))
        mean_abs=float(np.mean(np.abs(sig)))
        peak_abs=float(np.max(np.abs(sig)))
        output.update({f"{name}_mean": float(np.mean(sig)), f"{name}_std": float(np.std(sig)), f"{name}_variance": float(np.var(sig)), f"{name}_maximum":float(np.max(sig)),f"{name}_minimum":float(np.min(sig)),f"{name}_rms": rms, f"{name}_peak_to_peak": float(np.ptp(sig)), f"{name}_crest_factor": peak_abs/(rms+1e-12),f"{name}_shape_factor":rms/(mean_abs+1e-12),f"{name}_impulse_factor":peak_abs/(mean_abs+1e-12), f"{name}_kurtosis": float(np.nan_to_num(kurtosis(sig))), f"{name}_skewness": float(np.nan_to_num(skew(sig)))})
        centered = sig - np.mean(sig)
        windowed=centered*np.hanning(n) if n>2 else centered
        spectrum = np.abs(rfft(windowed))
        freqs = rfftfreq(n, d=1.0)
        output[f"{name}_dominant_frequency_cycles_sample"] = float(freqs[1:][np.argmax(spectrum[1:])] if n > 1 else 0)
        output[f"{name}_spectral_energy"] = float(np.sum(spectrum**2))
        output[f"{name}_spectral_centroid"] = float(np.sum(freqs*spectrum)/(np.sum(spectrum)+1e-12))
        centroid=output[f"{name}_spectral_centroid"]
        output[f"{name}_spectral_bandwidth"] = float(np.sqrt(np.sum(((freqs-centroid)**2)*spectrum)/(np.sum(spectrum)+1e-12)))
        probabilities=spectrum/(np.sum(spectrum)+1e-12)
        output[f"{name}_spectral_entropy"] = float(-np.sum(probabilities*np.log(probabilities+1e-12)))
        for band,(low,high) in enumerate(((0.0,0.1),(0.1,0.3),(0.3,0.5)),start=1):
            mask=(freqs>=low)&(freqs<high)
            output[f"{name}_band_{band}_energy"] = float(np.sum(spectrum[mask]**2))
    if "temperature" in data:
        temp = data["temperature"].dropna().to_numpy(dtype=float)
        if temp.size: output.update({"temperature_mean": float(temp.mean()), "temperature_max": float(temp.max()), "temperature_variation": float(temp.std())})
    if "time" in data and data.attrs.get("time_in_seconds", False):
        dt = np.diff(data["time"].to_numpy(dtype=float))
        if len(dt) and np.all(dt > 0) and float(np.std(dt) / max(np.mean(dt), 1e-12)) <= 0.05:
            output["sample_rate_hz"] = float(1 / np.mean(dt))
            output["duration_seconds"] = float(data["time"].iloc[-1] - data["time"].iloc[0])
    return output


MACHINE_FINGERPRINT_KEYS = (
    "x_rms", "y_rms", "z_rms", "magnitude_rms", "magnitude_crest_factor",
    "magnitude_kurtosis", "x_spectral_centroid", "y_spectral_centroid", "z_spectral_centroid",
    "x_dominant_frequency_cycles_sample", "y_dominant_frequency_cycles_sample", "z_dominant_frequency_cycles_sample",
)


def machine_match(query_features: dict[str, float], reference_rows: list[MachineReference], machines: dict[str, Machine] | None = None) -> dict[str, Any]:
    by_machine: dict[str, list[Any]] = {}
    for ref in reference_rows:
        by_machine.setdefault(ref.machine_id, []).append(ref)
    candidates = []
    condition_rejections = []
    for machine_id, machine_refs in by_machine.items():
        if len(machine_refs) < 3:
            continue
        vectors = [json.loads(ref.features_json) for ref in machine_refs]
        keys = [k for k in MACHINE_FINGERPRINT_KEYS if k in query_features and all(k in v for v in vectors)]
        if len(keys) < 6:
            continue
        matrix = np.asarray([[v[k] for k in keys] for v in vectors], dtype=float)
        center = np.median(matrix, axis=0)
        scale = np.median(np.abs(matrix - center), axis=0) * 1.4826
        fallback = np.std(matrix, axis=0)
        scale = np.where(scale > 1e-9, scale, np.where(fallback > 1e-9, fallback, 1.0))
        ref_distances = np.sqrt(np.mean(((matrix - center) / scale) ** 2, axis=1))
        q = np.asarray([query_features[k] for k in keys], dtype=float)
        distance = float(np.sqrt(np.mean(((q - center) / scale) ** 2)))
        nearest_reference = int(np.argmin(np.sqrt(np.mean(((matrix - q) / scale) ** 2, axis=1))))
        threshold = float(np.median(ref_distances) + 3.0 * max(float(np.median(np.abs(ref_distances - np.median(ref_distances))) * 1.4826), 0.15))
        machine = (machines or {}).get(machine_id)
        expected_rate = machine.sampling_frequency_hz if machine and machine.sampling_frequency_hz else float(np.median([r.sample_rate_hz for r in reference_rows if r.machine_id==machine_id and r.sample_rate_hz])) if any(r.machine_id==machine_id and r.sample_rate_hz for r in reference_rows) else None
        actual_rate = query_features.get("sample_rate_hz")
        if expected_rate and actual_rate and abs(actual_rate-expected_rate)/expected_rate > 0.05:
            condition_rejections.append({"machine_id":machine_id,"reason":"Sampling frequency differs by more than 5% from the registered profile."})
            continue
        temp = query_features.get("temperature_mean")
        if machine and temp is not None and ((machine.temperature_min is not None and temp < machine.temperature_min) or (machine.temperature_max is not None and temp > machine.temperature_max)):
            condition_rejections.append({"machine_id":machine_id,"reason":"Temperature is outside the configured operating range."})
            continue
        candidates.append({"machine_id": machine_id, "distance": distance, "acceptance_threshold": threshold, "reference_count": len(vectors), "reference_filename": getattr(machine_refs[nearest_reference], "filename", "")})
    candidates.sort(key=lambda r: r["distance"])
    if not candidates:
        if condition_rejections:
            return {"recognized":False,"status":"unknown_operating_condition","reason":"The recording conflicts with configured sample-rate or temperature limits. It may be an operating-condition mismatch; this is not proof of a different machine.","candidate":None,"candidates":[],"condition_rejections":condition_rejections}
        eligible = any(len(machine_refs) >= 3 for machine_refs in by_machine.values())
        if not eligible:
            return {"recognized": False, "status": "insufficient_machine_profile", "reason": "No registered engine profile has the minimum three compatible reference recordings. Machine identity and in-domain status cannot yet be screened.", "candidate": None, "candidates": []}
        return {"recognized":False,"status":"out_of_domain_signal","reason":"Signal is outside all eligible registered engine reference profiles. It may be non-engine vibration, another engine, or an incompatible sensor or operating condition; source type is not identified from vibration alone.","candidate":None,"candidates":[]}
    best = candidates[0]
    ambiguous = len(candidates) > 1 and candidates[1]["distance"] <= best["distance"] * 1.15 + 0.05
    in_profile = best["distance"] <= best["acceptance_threshold"]
    accepted = in_profile and not ambiguous
    status = "recognized" if accepted else "ambiguous_machine" if ambiguous else "out_of_domain_signal"
    return {
        "recognized": accepted,
        "status": status,
        "reason": "Matched one registered machine profile." if accepted else ("Multiple machine profiles overlap; identity is ambiguous." if ambiguous else "Signal is outside all eligible registered engine reference profiles. It may be non-engine vibration, another engine, or an incompatible sensor or operating condition; source type is not identified from vibration alone."),
        "candidate": best,
        "candidates": candidates,
        "operating_condition_status":"partially_verified" if query_features.get("sample_rate_hz") is not None else "unverified_missing_sample_rate",
        "operating_condition_limitations":["RPM and load are not inferred from this recording.","Sensor mounting and operating mode are not independently verified."] + ([] if query_features.get("sample_rate_hz") is not None else ["Sampling frequency is unavailable because timestamp units were not provided."]),
        "similarity_indicator": max(0.0, min(100.0, 100.0 * (1.0 - best["distance"] / max(best["acceptance_threshold"], 1e-9)))),
        "indicator_note": "Uncalibrated profile similarity indicator; not a probability or validated identity confidence.",
    }


def read_saved(ds: Dataset) -> pd.DataFrame:
    content = Path(ds.path).read_bytes()
    return process(content, ds.filename)[0]


def read_saved_signal_recordings(ds: Dataset) -> list[pd.DataFrame]:
    """Return independent worksheet/file signal captures, including unlabelled engine baseline files."""
    content = Path(ds.path).read_bytes()
    out: list[pd.DataFrame] = []
    for frame in read_frames(content, ds.filename):
        canonical, _ = canonicalize(frame)
        if not {"x", "y", "z"}.issubset(canonical.columns):
            continue
        for col in canonical.columns:
            if col != "label": canonical[col] = pd.to_numeric(canonical[col], errors="coerce")
        canonical = canonical.dropna(subset=["x", "y", "z"]).drop_duplicates().reset_index(drop=True)
        if len(canonical) >= 32:
            out.append(canonical)
    return out


def training_signal_profile(parameter_id: str) -> list[SimpleNamespace]:
    """Use recordings saved in the Training Data tab as the engine-in-scope reference envelope."""
    with Session() as session:
        datasets = list(session.scalars(select(Dataset).where(Dataset.parameter_id == parameter_id)))
    references = []
    for dataset in datasets:
        try:
            for frame in read_saved_signal_recordings(dataset):
                values = features(frame)
                references.append(SimpleNamespace(machine_id="training-data-engine-profile", filename=dataset.filename, features_json=json.dumps(values), sample_rate_hz=values.get("sample_rate_hz")))
        except Exception as exc:
            log.warning("Skipping unavailable engine profile recording %s: %s", dataset.id, exc)
    return references


def classify_from_labelled_recordings(parameter_id: str, query_features: dict[str, float]) -> dict[str, Any]:
    """Compare a query against every saved labelled recording without a separate model-training action."""
    with Session() as session:
        datasets = list(session.scalars(select(Dataset).where(Dataset.parameter_id == parameter_id, Dataset.labelled.is_(True))))
    references: list[dict[str, Any]] = []
    for dataset in datasets:
        try:
            for recording in read_saved_recordings(dataset):
                label = str(recording.attrs.get("condition", "")).strip()
                if not label:
                    continue
                references.append({"label": label, "filename": dataset.filename, "features": features(recording)})
        except Exception as exc:
            log.warning("Skipping unavailable labelled training recording %s: %s", dataset.id, exc)
    labels = sorted({reference["label"] for reference in references})
    if len(labels) < 2:
        return {"recognized": False, "status": "insufficient_labelled_references", "reason": "Save recordings for at least two confirmed conditions (for example Best and Fault) before analysis.", "candidate": None, "similarity_indicator": None}
    excluded = {"sample_count", "sample_rate_hz", "duration_seconds"}
    keys = sorted(set(query_features).intersection(*(set(reference["features"]) for reference in references)) - excluded)
    keys = [key for key in keys if isinstance(query_features.get(key), (int, float)) and all(isinstance(reference["features"].get(key), (int, float)) for reference in references)]
    if len(keys) < 6:
        return {"recognized": False, "status": "insufficient_labelled_references", "reason": "The saved labelled recordings do not share enough compatible vibration features for comparison.", "candidate": None, "similarity_indicator": None}
    matrix = np.asarray([[float(reference["features"][key]) for key in keys] for reference in references], dtype=float)
    query = np.asarray([float(query_features[key]) for key in keys], dtype=float)
    center = np.median(matrix, axis=0)
    scale = np.median(np.abs(matrix - center), axis=0) * 1.4826
    scale = np.where(scale > 1e-9, scale, np.std(matrix, axis=0))
    scale = np.where(scale > 1e-9, scale, np.maximum(np.abs(center) * 0.01, 1e-6))
    distances = np.sqrt(np.mean(((matrix - query) / scale) ** 2, axis=1))
    nearest_index = int(np.argmin(distances))
    # A conservative floor allows small capture variation; the data-derived cap
    # adapts to the spread of the saved reference captures without unbounded growth.
    reference_neighbours = []
    if len(matrix) > 1:
        pairwise = np.sqrt(np.mean(((matrix[:, None, :] - matrix[None, :, :]) / scale) ** 2, axis=2))
        np.fill_diagonal(pairwise, np.inf)
        reference_neighbours = np.min(pairwise, axis=1).tolist()
    threshold = max(2.0, min(4.0, float(np.percentile(reference_neighbours, 90)) * 1.5)) if reference_neighbours else 2.0
    distance = float(distances[nearest_index])
    accepted = distance <= threshold
    candidate = {"label": references[nearest_index]["label"], "reference_filename": references[nearest_index]["filename"], "distance": distance, "acceptance_threshold": threshold}
    return {
        "recognized": accepted,
        "status": "recognized" if accepted else "out_of_domain_signal",
        "reason": "Matched the closest labelled Training Data recording." if accepted else "This recording is outside the saved labelled Best/Fault reference range; it is reported as unrecognized rather than assigned a condition.",
        "candidate": candidate,
        "similarity_indicator": max(0.0, min(100.0, 100.0 * (1.0 - distance / threshold))),
        "reference_count": len(references),
        "labels": labels,
        "warnings": ["A small set of recordings gives a rough reference match only; add independent captures for each condition."] if len(references) < 10 else [],
    }


def save_vehicle_photo(content: bytes, filename: str) -> tuple[str, str]:
    from PIL import Image, ImageOps, UnidentifiedImageError
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(413, "Vehicle photo must be 8 MB or smaller.")
    try:
        with Image.open(BytesIO(content)) as source:
            if source.width * source.height > 20_000_000:
                raise HTTPException(413, "Vehicle photo dimensions exceed the 20 megapixel limit.")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((2400, 1800))
            photo_dir = DATA / "vehicle_photos"
            photo_dir.mkdir(parents=True, exist_ok=True)
            photo_name = f"{uuid.uuid4()}.jpg"
            photo_path = photo_dir / photo_name
            image.save(photo_path, format="JPEG", quality=88, optimize=True)
            return str(photo_path), safe_name(filename)
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(422, "Vehicle photo must be a valid JPEG, PNG, or WebP image.") from exc


def read_saved_recordings(ds: Dataset) -> list[pd.DataFrame]:
    """Keep worksheets separate: one worksheet is one independent recording unit."""
    content = Path(ds.path).read_bytes()
    out = []
    for sheet_no,frame in enumerate(read_frames(content, ds.filename)):
        canonical, _ = canonicalize(frame)
        if {"x", "y", "z"}.issubset(canonical.columns) and "label" not in canonical and ds.label_override:
            canonical["label"] = ds.label_override
        elif ds.label_override and "label" in canonical:
            canonical["label"] = canonical["label"].fillna(ds.label_override)
        if not {"x", "y", "z", "label"}.issubset(canonical.columns):
            continue
        for label, part in canonical.groupby("label", dropna=True, sort=False):
            for col in part.columns:
                if col != "label": part[col] = pd.to_numeric(part[col], errors="coerce")
            part = part.dropna(subset=["x", "y", "z"]).drop_duplicates().reset_index(drop=True)
            if len(part) >= 3:
                part.attrs["condition"] = str(label)
                part.attrs["recording_group"] = sheet_no
                out.append(part)
    return out


@app.exception_handler(Exception)
async def internal_error(_, exc: Exception):
    log.exception("Unhandled API error", exc_info=exc)
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/api/health")
def health():
    # Keep the platform liveness check independent of database availability.
    # Database access is exercised by the API operations themselves.
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@app.get("/api/parameters")
def get_parameters():
    with Session() as s: return [{"id": p.id, "name": p.name, "description": p.description, "enabled": p.enabled, "created_at": p.created_at.isoformat()} for p in s.scalars(select(Parameter).order_by(Parameter.created_at))]


@app.post("/api/parameters", status_code=201)
def create_parameter(body: ParameterIn):
    with Session.begin() as s:
        if s.scalar(select(Parameter).where(Parameter.name.ilike(body.name.strip()))): raise HTTPException(409, "A parameter with that name already exists.")
        p = Parameter(name=body.name.strip(), description=body.description); s.add(p); s.flush()
        return {"id": p.id, "name": p.name, "description": p.description, "enabled": p.enabled}


@app.put("/api/parameters/{parameter_id}")
def update_parameter(parameter_id: str, body: ParameterIn):
    with Session.begin() as s:
        p=s.get(Parameter,parameter_id)
        if not p: raise HTTPException(404,"Parameter not found.")
        p.name=body.name.strip(); p.description=body.description
        return {"id":p.id,"name":p.name,"description":p.description,"enabled":p.enabled}


@app.patch("/api/parameters/{parameter_id}/status")
def set_parameter_status(parameter_id: str, body: StatusIn):
    with Session.begin() as s:
        p=s.get(Parameter,parameter_id)
        if not p: raise HTTPException(404,"Parameter not found.")
        p.enabled=body.enabled; return {"id":p.id,"enabled":p.enabled}


@app.delete("/api/parameters/{parameter_id}")
def delete_parameter(parameter_id: str):
    with Session.begin() as s:
        p=s.get(Parameter,parameter_id)
        if not p: raise HTTPException(404,"Parameter not found.")
        if s.scalar(select(Dataset.id).where(Dataset.parameter_id==parameter_id)) or s.scalar(select(Prediction.id).where(Prediction.parameter_id==parameter_id)):
            p.enabled=False; return {"archived":True,"message":"Parameter retained because it has dataset or prediction history."}
        s.delete(p); return {"deleted":True}


def machine_view(m: Machine, reference_count: int = 0) -> dict[str, Any]:
    return {"id":m.id,"name":m.name,"category":m.category,"manufacturer":m.manufacturer,"model":m.model,"machine_type":m.machine_type,"axes":m.axes,"sensor_type":m.sensor_type,"mounting_location":m.mounting_location,"sampling_frequency_hz":m.sampling_frequency_hz,"operating_rpm":m.operating_rpm,"operating_load":m.operating_load,"temperature_min":m.temperature_min,"temperature_max":m.temperature_max,"profile_status":m.profile_status,"reference_recordings":reference_count,"enabled":m.enabled,"created_at":m.created_at.isoformat()}


@app.get("/api/machines")
def get_machines(include_archived: bool = False):
    with Session() as s:
        q=select(Machine).order_by(Machine.created_at.desc())
        if not include_archived: q=q.where(Machine.enabled.is_(True))
        rows=list(s.scalars(q))
        return [machine_view(m,len(list(s.scalars(select(MachineReference.id).where(MachineReference.machine_id==m.id))))) for m in rows]


@app.post("/api/machines", status_code=201)
def register_machine(body: MachineIn):
    with Session.begin() as s:
        if s.scalar(select(Machine.id).where(Machine.name.ilike(body.name.strip()))): raise HTTPException(409,"A machine with that name already exists.")
        m=Machine(**body.model_dump(exclude={"name"}),name=body.name.strip()); s.add(m); s.flush()
        return machine_view(m)


@app.put("/api/machines/{machine_id}")
def update_machine(machine_id: str, body: MachineIn):
    with Session.begin() as s:
        m=s.get(Machine,machine_id)
        if not m: raise HTTPException(404,"Machine not found.")
        for key,value in body.model_dump().items(): setattr(m,key,value.strip() if isinstance(value,str) else value)
        return machine_view(m)


@app.patch("/api/machines/{machine_id}/status")
def set_machine_status(machine_id: str, body: MachineStatusIn):
    with Session.begin() as s:
        m=s.get(Machine,machine_id)
        if not m: raise HTTPException(404,"Machine not found.")
        m.enabled=body.enabled
        return {"id":m.id,"enabled":m.enabled,"profile_status":m.profile_status}


@app.post("/api/machines/{machine_id}/references", status_code=201)
async def add_machine_reference(machine_id: str, confirmed_independent_recording: bool = Form(False), file: UploadFile = File(...)):
    if not confirmed_independent_recording: raise HTTPException(422,"Confirm this is a new, independent recording before adding it to a machine profile.")
    with Session() as s:
        machine=s.get(Machine,machine_id)
        if not machine or not machine.enabled: raise HTTPException(404,"Active machine not found.")
    name=safe_name(file.filename or "reference")
    limit=int(os.getenv("NPMU_MAX_UPLOAD_MB","25"))*1024*1024
    content=await file.read(limit+1)
    if not content: raise HTTPException(422,"The uploaded reference recording is empty.")
    if len(content)>limit: raise HTTPException(413,"Upload exceeds the configured size limit.")
    digest=hashlib.sha256(content).hexdigest()
    data,summary=process(content,name)
    feat=features(data)
    with Session.begin() as s:
        if s.scalar(select(MachineReference.id).where(MachineReference.sha256==digest)):
            raise HTTPException(409,"This recording is already present in a registered machine profile.")
        m=s.get(Machine,machine_id)
        path=DATA/f"machine_{machine_id}_{uuid.uuid4()}_{name}"; path.write_bytes(content)
        ref=MachineReference(machine_id=machine_id,filename=name,sha256=digest,storage_path=str(path),features_json=json.dumps(feat),sample_rate_hz=feat.get("sample_rate_hz"),duration_seconds=feat.get("duration_seconds"));s.add(ref);s.flush()
        count=int(s.scalar(select(func.count(MachineReference.id)).where(MachineReference.machine_id==machine_id)) or 0)
        m.profile_status="ready_for_screening" if count>=3 else "needs_more_reference_recordings"
        return {"id":ref.id,"machine_id":machine_id,"filename":name,"reference_recordings":count,"profile_status":m.profile_status,"quality":summary,"message":"Reference profile is for screening only; identity thresholds are not calibrated or uniquely identifying."}


@app.post("/api/machines/identify")
async def identify_machine(file: UploadFile = File(...)):
    name=safe_name(file.filename or "recording")
    limit=int(os.getenv("NPMU_MAX_UPLOAD_MB","25"))*1024*1024
    content=await file.read(limit+1)
    if not content: raise HTTPException(422,"The uploaded file is empty.")
    if len(content)>limit: raise HTTPException(413,"Upload exceeds the configured size limit.")
    data,quality=process(content,name); feat=features(data)
    with Session() as s:
        refs=list(s.scalars(select(MachineReference).join(Machine,Machine.id==MachineReference.machine_id).where(Machine.enabled.is_(True))))
        machines={m.id:m for m in s.scalars(select(Machine).where(Machine.enabled.is_(True)))}
    result=machine_match(feat,refs,machines)
    candidate=result.get("candidate")
    if candidate and candidate["machine_id"] in machines:
        m=machines[candidate["machine_id"]]
        result["machine"]={"id":m.id,"name":m.name,"manufacturer":m.manufacturer,"model":m.model,"category":m.category}
    result["machine_id"]=candidate["machine_id"] if result["recognized"] and candidate else "Unknown"
    result["fault_diagnosis_performed"]=False
    result["quality"]=quality
    if not result["recognized"]:
        digest=hashlib.sha256(content).hexdigest();path=DATA/f"unknown_{uuid.uuid4()}_{name}";path.write_bytes(content)
        with Session.begin() as s:
            s.add(UnknownRecording(filename=name,sha256=digest,storage_path=str(path),features_json=json.dumps(feat),reason=result["reason"],best_machine_id=candidate["machine_id"] if candidate else None,similarity_distance=candidate["distance"] if candidate else None))
    return result


@app.get("/api/unknown-recordings")
def list_unknown_recordings(status: str | None = None):
    with Session() as s:
        q=select(UnknownRecording).order_by(UnknownRecording.created_at.desc())
        if status:q=q.where(UnknownRecording.status==status)
        return [{"id":u.id,"filename":u.filename,"created_at":u.created_at.isoformat(),"reason":u.reason,"best_machine_id":u.best_machine_id,"similarity_distance":u.similarity_distance,"status":u.status,"verified_fault_label":u.verified_fault_label,"features":json.loads(u.features_json),"administrator_notes":u.administrator_notes} for u in s.scalars(q)]


@app.patch("/api/unknown-recordings/{recording_id}/review")
def review_unknown_recording(recording_id: str, body: UnknownReviewIn):
    with Session.begin() as s:
        u=s.get(UnknownRecording,recording_id)
        if not u: raise HTTPException(404,"Unknown recording not found.")
        machine=s.get(Machine,body.machine_id) if body.machine_id else None
        if body.status=="approved" and not machine: raise HTTPException(422,"Select a registered machine before approving this recording.")
        u.status=body.status;u.best_machine_id=machine.id if machine else u.best_machine_id;u.verified_fault_label=body.verified_fault_label;u.administrator_notes=body.administrator_notes
        if body.status=="approved" and machine:
            if not s.scalar(select(MachineReference.id).where(MachineReference.sha256==u.sha256)):
                ref=MachineReference(machine_id=machine.id,filename=u.filename,sha256=u.sha256,storage_path=u.storage_path,features_json=u.features_json)
                s.add(ref)
                count=int(s.scalar(select(func.count(MachineReference.id)).where(MachineReference.machine_id==machine.id)) or 0)+1
                machine.profile_status="ready_for_screening" if count>=3 else "needs_more_reference_recordings"
        return {"id":u.id,"status":u.status,"machine_id":u.best_machine_id,"verified_fault_label":u.verified_fault_label}


@app.post("/api/datasets/upload", status_code=201)
async def upload_dataset(parameter_id: str = Form(...), file: UploadFile = File(...), confirmed_label: str = Form("")):
    with Session() as s:
        p=s.get(Parameter,parameter_id)
        if not p: raise HTTPException(404,"Parameter not found.")
        if not p.enabled: raise HTTPException(409,"Enable this parameter before importing data.")
    name=safe_name(file.filename or "upload")
    content=await file.read(int(os.getenv("NPMU_MAX_UPLOAD_MB","25"))*1024*1024+1)
    if not content: raise HTTPException(422,"The uploaded file is empty.")
    if len(content)>int(os.getenv("NPMU_MAX_UPLOAD_MB","25"))*1024*1024: raise HTTPException(413,"Upload exceeds the configured size limit.")
    digest=hashlib.sha256(content).hexdigest()
    data,summary=process(content,name)
    label_override=""
    if not summary["labelled"] and confirmed_label.strip():
        label_override=confirmed_label.strip()[:120]
        summary["labelled"]=True
        summary["label_source"]="user_confirmed_upload_label"
    if data["label"].isna().any() if "label" in data else False: summary["warnings"].append("Unlabelled rows retained as unlabelled; no condition label was assigned.")
    with Session.begin() as s:
        dup=s.scalar(select(Dataset).where(Dataset.parameter_id==parameter_id,Dataset.sha256==digest))
        if dup: raise HTTPException(409,"This file was already imported for the selected parameter.")
        path=DATA/f"{uuid.uuid4()}_{name}"; path.write_bytes(content)
        ds=Dataset(parameter_id=parameter_id,filename=name,sha256=digest,path=str(path),row_count=summary["rows"],valid_rows=summary["valid_rows"],rejected_rows=summary["rejected_rows"],columns_json=json.dumps(summary["column_mappings"]),labelled=summary["labelled"],label_override=label_override); s.add(ds); s.flush()
        return {"id":ds.id,"filename":name,**summary,"preview":data.head(10).replace({np.nan:None}).to_dict(orient="records")}


@app.post("/api/datasets/preview")
async def preview_dataset(file: UploadFile = File(...)):
    name=safe_name(file.filename or "preview")
    limit=int(os.getenv("NPMU_MAX_UPLOAD_MB","25"))*1024*1024
    content=await file.read(limit+1)
    if not content: raise HTTPException(422,"The uploaded file is empty.")
    if len(content)>limit: raise HTTPException(413,"Upload exceeds the configured size limit.")
    data,summary=process(content,name)
    summary["features"]=features(data)
    summary["available_columns"]=list(data.columns)
    summary["preview"]=data.head(10).replace({np.nan:None}).to_dict(orient="records")
    return summary


@app.get("/api/datasets")
def list_datasets(parameter_id: str | None = None):
    with Session() as s:
        q=select(Dataset).order_by(Dataset.imported_at.desc())
        if parameter_id: q=q.where(Dataset.parameter_id==parameter_id)
        result=[]
        for d in s.scalars(q):
            labels=[d.label_override] if d.label_override else []
            if not labels and d.labelled:
                try:
                    stored=read_saved(d)
                    if "label" in stored: labels=sorted(str(x) for x in stored["label"].dropna().unique())
                except Exception: labels=[]
            result.append({"id":d.id,"parameter_id":d.parameter_id,"filename":d.filename,"row_count":d.row_count,"valid_rows":d.valid_rows,"rejected_rows":d.rejected_rows,"labelled":d.labelled,"label_override":d.label_override,"labels":labels,"imported_at":d.imported_at.isoformat()})
        return result


@app.delete("/api/datasets/{dataset_id}")
def remove_dataset(dataset_id: str):
    with Session.begin() as s:
        d=s.get(Dataset,dataset_id)
        if not d: raise HTTPException(404,"Dataset not found.")
        Path(d.path).unlink(missing_ok=True); s.delete(d); return {"deleted":True}


@app.post("/api/training/{parameter_id}")
def train(parameter_id: str):
    with Session() as s:
        p=s.get(Parameter,parameter_id)
        if not p or not p.enabled: raise HTTPException(404,"Enabled parameter not found.")
        datasets=list(s.scalars(select(Dataset).where(Dataset.parameter_id==parameter_id,Dataset.labelled.is_(True))))
    if not datasets: raise HTTPException(422,"No labelled datasets are available. Unlabelled recordings remain excluded from training.")
    frames=[]; group=[]
    for ds in datasets:
        for d in read_saved_recordings(ds):
            f=features(d); frames.append((f,d.attrs["condition"])); group.append(f"{ds.id}:{d.attrs['recording_group']}")
    labels=sorted({label for _,label in frames})
    if len(labels)<2: raise HTTPException(422,"At least two confirmed condition labels are required for supervised training.")
    cols=sorted(set.intersection(*(set(f) for f,_ in frames))-{"sample_count"})
    X=pd.DataFrame([{k:f[k] for k in cols} for f,_ in frames]).replace([np.inf,-np.inf],np.nan)
    y=np.array([label for _,label in frames])
    if len(frames)<4: raise HTTPException(422,"Insufficient independent labelled recordings to train and validate without recording-level leakage.")
    algorithms={"RandomForest":RandomForestClassifier(n_estimators=250,class_weight="balanced",random_state=42),"SVM":SVC(probability=True,class_weight="balanced",random_state=42),"GradientBoosting":GradientBoostingClassifier(random_state=42),"KNN":KNeighborsClassifier(n_neighbors=min(3,max(1,len(y)//2)))}
    unique_groups=np.unique(group)
    if len(unique_groups)<4: raise HTTPException(422,"Insufficient independent recordings for a reliable held-out validation; provide at least four labelled recordings across classes.")
    # Use a grouped holdout large enough to represent each class on both sides.
    test_group_count=max(2,int(np.ceil(0.25*len(unique_groups))))
    splitter=GroupShuffleSplit(n_splits=128,test_size=test_group_count,random_state=42)
    split=next(((train_idx,test_idx) for train_idx,test_idx in splitter.split(X,y,groups=group)
                if len(set(y[train_idx]))==len(labels) and len(set(y[test_idx]))==len(labels)),None)
    if split is None: raise HTTPException(422,"Could not create a recording-level holdout containing every condition in both training and validation. Add more independent recordings for each condition.")
    train_idx,test_idx=split
    scores=[]
    for name,clf in algorithms.items():
        pipe=make_pipeline(SimpleImputer(strategy="median"),StandardScaler(),clf)
        pipe.fit(X.iloc[train_idx],y[train_idx]); pred=pipe.predict(X.iloc[test_idx])
        scores.append((float(np.mean(pred==y[test_idx])),name,pipe,classification_report(y[test_idx],pred,output_dict=True,zero_division=0),confusion_matrix(y[test_idx],pred,labels=labels).tolist()))
    accuracy,name,model,report,matrix=max(scores,key=lambda row:row[0])
    # Training uses every labelled recording after algorithm selection; evaluation above remains recording-wise holdout.
    model.fit(X,y)
    ood_pipeline=make_pipeline(SimpleImputer(strategy="median"),StandardScaler(),IsolationForest(contamination=0.05,random_state=42))
    ood_pipeline.fit(X)
    bundle={"model":model,"ood_model":ood_pipeline,"columns":cols,"classes":labels,"algorithm":name,"threshold":0.55,"dataset_version":hashlib.sha256("".join(sorted(d.sha256 for d in datasets)).encode()).hexdigest()}
    version=str(uuid.uuid4()); out=MODELS/f"{parameter_id}_{version}.joblib"; joblib.dump(bundle,out)
    metrics={"validation_status":"recording_level_holdout","holdout_accuracy":accuracy,"class_metrics":report,"confusion_matrix":matrix,"classes":labels,"algorithm_comparison":{x[1]:x[0] for x in scores},"recordings":len(frames),"validation_recordings":len(test_idx),"limitations":"Small dataset metrics are exploratory and are not production validation."}
    with Session.begin() as s:
        mv=ModelVersion(id=version,parameter_id=parameter_id,algorithm=name,path=str(out),metrics_json=json.dumps(metrics),dataset_version=bundle["dataset_version"]); s.add(mv)
    return {"job_id":version,"status":"completed","model_version":version,"algorithm":name,"metrics":metrics}


@app.get("/api/models/{parameter_id}")
def models(parameter_id: str):
    with Session() as s: return [{"id":m.id,"algorithm":m.algorithm,"dataset_version":m.dataset_version,"metrics":json.loads(m.metrics_json),"created_at":m.created_at.isoformat()} for m in s.scalars(select(ModelVersion).where(ModelVersion.parameter_id==parameter_id).order_by(ModelVersion.created_at.desc()))]


@app.post("/api/predictions/analyze")
async def analyze(parameter_id: str = Form(...), file: UploadFile = File(...), vehicle_photo: UploadFile | None = File(None), vehicle_number: str = Form(""), owner_name: str = Form(""), vehicle_model: str = Form("")):
    name=safe_name(file.filename or "upload")
    limit=int(os.getenv("NPMU_MAX_UPLOAD_MB","25"))*1024*1024
    content=await file.read(limit+1)
    if not content: raise HTTPException(422,"The uploaded vibration file is empty.")
    if len(content)>limit: raise HTTPException(413,"Vibration upload exceeds the configured size limit.")
    with Session() as session: parameter=session.get(Parameter,parameter_id)
    if not parameter or not parameter.enabled: raise HTTPException(404,"Enabled monitoring parameter not found.")
    data,summary=process(content,name); feat=features(data)
    photo_path=""; photo_name=""
    if vehicle_photo and vehicle_photo.filename:
        photo_content=await vehicle_photo.read(8*1024*1024+1)
        if not photo_content: raise HTTPException(422,"The selected vehicle photo is empty.")
        photo_path,photo_name=save_vehicle_photo(photo_content,vehicle_photo.filename)
    identity=classify_from_labelled_recordings(parameter_id,feat)
    candidate=identity.get("candidate") or {}
    metadata={"vehicle_number":vehicle_number[:80],"owner_name":owner_name[:120],"vehicle_model":vehicle_model[:160],"vehicle_photo_path":photo_path,"vehicle_photo_filename":photo_name,"engine_profile_status":identity.get("status"),"closest_reference_recording":candidate.get("reference_filename") or "","similarity_indicator":identity.get("similarity_indicator"),"similarity_note":"Uncalibrated nearest labelled-recording match indicator; not a probability.","valid_samples":int(summary.get("valid_rows",feat.get("sample_count",0)))}
    if not identity["recognized"]:
        digest=hashlib.sha256(content).hexdigest();unknown_path=DATA/f"unknown_{uuid.uuid4()}_{name}";unknown_path.write_bytes(content)
        status=identity.get("status")
        condition="UNRECOGNIZED DATA" if status=="out_of_domain_signal" else "LABELLED TRAINING DATA INSUFFICIENT"
        with Session.begin() as session:
            unknown=UnknownRecording(filename=name,sha256=digest,storage_path=str(unknown_path),features_json=json.dumps(feat),reason=identity["reason"],best_machine_id=None,similarity_distance=candidate.get("distance"));session.add(unknown)
            record=Prediction(parameter_id=parameter_id,filename=name,label=condition,rejected=True,reason=identity["reason"],confidence=None,anomaly_score=candidate.get("distance"),features_json=json.dumps(feat),metadata_json=json.dumps(metadata),model_version="",machine_id=None);session.add(record);session.flush()
            return {"id":record.id,"parameter_id":parameter_id,"filename":name,"engine_profile_status":status,"fault_diagnosis_performed":False,"condition":condition,"rejected":True,"rejection_reason":identity["reason"],"detection_type":"unrecognized_recording" if status=="out_of_domain_signal" else "insufficient_labelled_references","features":feat,"model_version":None,"unknown_recording_id":unknown.id,"closest_reference_recording":metadata["closest_reference_recording"],"similarity_indicator":metadata["similarity_indicator"],"similarity_note":metadata["similarity_note"],"warnings":identity.get("warnings",[]),"vehicle_photo_attached":bool(photo_path)}
    label=candidate["label"]
    record=Prediction(parameter_id=parameter_id,filename=name,label=label,rejected=False,reason="",confidence=None,anomaly_score=candidate["distance"],features_json=json.dumps(feat),metadata_json=json.dumps(metadata),model_version="",machine_id=None)
    with Session.begin() as session: session.add(record);session.flush();record_id=record.id
    return {"id":record_id,"parameter_id":parameter_id,"filename":name,"engine_profile_status":"recognized","fault_diagnosis_performed":True,"condition":label,"rejected":False,"rejection_reason":"","detection_method":"nearest_labelled_training_recording","confidence_indicator":None,"anomaly_score":candidate["distance"],"features":feat,"model_version":None,"dataset_coverage":{"labelled_recordings":identity["reference_count"],"conditions":identity["labels"]},"warnings":identity.get("warnings",[])+summary["warnings"],"closest_reference_recording":metadata["closest_reference_recording"],"similarity_indicator":metadata["similarity_indicator"],"similarity_note":metadata["similarity_note"],"vehicle_photo_attached":bool(photo_path)}


@app.get("/api/predictions/history")
def history(parameter_id: str | None = None):
    with Session() as s:
        q=select(Prediction).order_by(Prediction.created_at.desc())
        if parameter_id:q=q.where(Prediction.parameter_id==parameter_id)
        return [{"id":p.id,"parameter_id":p.parameter_id,"machine_id":p.machine_id,"filename":p.filename,"condition":p.label,"rejected":p.rejected,"rejection_reason":p.reason,"confidence_indicator":p.confidence,"anomaly_score":p.anomaly_score,"model_version":p.model_version,"created_at":p.created_at.isoformat(),"features":json.loads(p.features_json),"metadata":{key:value for key,value in json.loads(p.metadata_json or "{}").items() if key != "vehicle_photo_path"} | {"vehicle_photo_attached":bool(json.loads(p.metadata_json or "{}").get("vehicle_photo_path"))} } for p in s.scalars(q)]


@app.get("/api/predictions/{prediction_id}")
def prediction(prediction_id: str):
    with Session() as session:
        record=session.get(Prediction,prediction_id)
        if not record: raise HTTPException(404,"Prediction not found.")
        metadata=json.loads(record.metadata_json or "{}")
        public_metadata={key:value for key,value in metadata.items() if key!="vehicle_photo_path"}
        public_metadata["vehicle_photo_attached"]=bool(metadata.get("vehicle_photo_path"))
        return {"id":record.id,"parameter_id":record.parameter_id,"machine_id":record.machine_id,"filename":record.filename,"condition":record.label,"rejected":record.rejected,"rejection_reason":record.reason,"confidence_indicator":record.confidence,"anomaly_score":record.anomaly_score,"model_version":record.model_version,"created_at":record.created_at.isoformat(),"features":json.loads(record.features_json),"metadata":public_metadata}


@app.get("/api/reports/{report_id}/download")
def download_report(report_id: str):
    import html
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Image as PdfImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    with Session() as session:
        record=session.get(Prediction,report_id)
        if not record: raise HTTPException(404,"Prediction not found.")
        metadata=json.loads(record.metadata_json or "{}")
        report_data={"id":record.id,"created_at":record.created_at,"filename":re.sub(r"^unknown_[0-9a-f-]{36}_","",record.filename,flags=re.IGNORECASE),"condition":record.label,"rejected":record.rejected,"rejection_reason":record.reason,"features":json.loads(record.features_json or "{}")}
    path=DATA/f"report_{report_id}.pdf"
    ink=colors.HexColor("#1c293b");muted=colors.HexColor("#50627a");border=colors.HexColor("#d6dee8");pale=colors.HexColor("#f7f9fc")
    title_style=ParagraphStyle("ReportTitle",fontName="Helvetica-Bold",fontSize=18,leading=22,textColor=ink,spaceAfter=3)
    subtitle_style=ParagraphStyle("ReportSubtitle",fontName="Helvetica",fontSize=8.5,leading=12,textColor=muted,spaceAfter=17)
    label_style=ParagraphStyle("ReportLabel",fontName="Helvetica",fontSize=7,leading=9,textColor=muted)
    value_style=ParagraphStyle("ReportValue",fontName="Helvetica-Bold",fontSize=9,leading=12,textColor=ink)
    section_style=ParagraphStyle("ReportSection",fontName="Helvetica-Bold",fontSize=11,leading=14,textColor=ink)
    body_style=ParagraphStyle("ReportBody",fontName="Helvetica",fontSize=8.5,leading=12.5,textColor=muted,spaceAfter=7)
    footer_style=ParagraphStyle("ReportFooter",fontName="Helvetica",fontSize=6.5,leading=8,textColor=muted)
    def safe_paragraph(value: Any, style: ParagraphStyle) -> Paragraph:
        return Paragraph(html.escape(str(value or "Not provided")).replace("\n","<br/>"),style)
    def info_card(label: str, value: Any) -> Table:
        card=Table([[safe_paragraph(label.upper(),label_style)],[safe_paragraph(value,value_style)]],colWidths=[(letter[0]-1.1*inch)/2-8])
        card.setStyle(TableStyle([("BOX",(0,0),(-1,-1),0.65,border),("BACKGROUND",(0,0),(-1,-1),colors.white),("LEFTPADDING",(0,0),(-1,-1),9),("RIGHTPADDING",(0,0),(-1,-1),9),("TOPPADDING",(0,0),(-1,-1),7),("BOTTOMPADDING",(0,0),(-1,-1),7)]))
        return card
    def section_heading(text: str) -> Table:
        heading=Table([[safe_paragraph(text,section_style)]],colWidths=[letter[0]-1.1*inch])
        heading.setStyle(TableStyle([("LINEBELOW",(0,0),(-1,-1),0.7,border),("LEFTPADDING",(0,0),(-1,-1),0),("RIGHTPADDING",(0,0),(-1,-1),0),("TOPPADDING",(0,0),(-1,-1),8),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        return heading
    created=report_data["created_at"]
    if created.tzinfo is None: created=created.replace(tzinfo=timezone.utc)
    created=created.astimezone().strftime("%m/%d/%Y, %I:%M:%S %p")
    similarity=metadata.get("similarity_indicator")
    similarity_text=f"{float(similarity):.0f}% (not a calibrated probability)" if isinstance(similarity,(int,float)) else "Not available"
    closest=metadata.get("closest_reference_recording") or "Not available"
    valid_samples=metadata.get("valid_samples",report_data["features"].get("sample_count"))
    if valid_samples is None:
        valid_samples="Not recorded"
    else:
        numeric_samples=float(valid_samples)
        valid_samples=str(int(numeric_samples)) if numeric_samples.is_integer() else f"{numeric_samples:g}"
    story=[Paragraph("Engine Health Monitoring Report",title_style),Paragraph("AI-Based Engine Health Monitoring Using Vibration Data - NPMU Predictive Engine Intelligence",subtitle_style)]
    metadata_rows=[
        [info_card("Vehicle number / registration",metadata.get("vehicle_number")),info_card("Owner name",metadata.get("owner_name"))],
        [info_card("Vehicle make / model / type",metadata.get("vehicle_model")),info_card("Analysis date & time",created)],
        [info_card("Vibration data file",report_data["filename"]),info_card("Closest reference recording",closest)],
    ]
    metadata_table=Table(metadata_rows,colWidths=[(letter[0]-1.1*inch)/2]*2,hAlign="LEFT")
    metadata_table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),0),("RIGHTPADDING",(0,0),(-1,-1),0),("TOPPADDING",(0,0),(-1,-1),0),("BOTTOMPADDING",(0,0),(-1,-1),8)]))
    result_card=Table([[safe_paragraph("PREDICTED ENGINE CONDITION",label_style)],[safe_paragraph(report_data["condition"],ParagraphStyle("Condition",fontName="Helvetica-Bold",fontSize=14,leading=18,textColor=ink))],[safe_paragraph(f"Similarity indicator: {similarity_text}",body_style)]],colWidths=[letter[0]-1.1*inch])
    result_card.setStyle(TableStyle([("BOX",(0,0),(-1,-1),0.7,border),("BACKGROUND",(0,0),(-1,-1),colors.white),("LEFTPADDING",(0,0),(-1,-1),12),("RIGHTPADDING",(0,0),(-1,-1),12),("TOPPADDING",(0,0),(-1,-1),10),("BOTTOMPADDING",(0,0),(-1,-1),3)]))
    sample_card=Table([[safe_paragraph("VALID SAMPLES",label_style)],[safe_paragraph(valid_samples,value_style)]],colWidths=[letter[0]-1.1*inch])
    sample_card.setStyle(TableStyle([("BOX",(0,0),(-1,-1),0.65,border),("BACKGROUND",(0,0),(-1,-1),pale),("LEFTPADDING",(0,0),(-1,-1),10),("RIGHTPADDING",(0,0),(-1,-1),10),("TOPPADDING",(0,0),(-1,-1),8),("BOTTOMPADDING",(0,0),(-1,-1),8)]))
    photo_path=Path(metadata.get("vehicle_photo_path") or "")
    photo_dir=(DATA/"vehicle_photos").resolve()
    photo_panel=None
    if photo_path.is_file() and photo_path.resolve().parent==photo_dir:
        from PIL import Image
        with Image.open(photo_path) as image: width,height=image.size
        scale=min(1.25*inch/width,0.9*inch/height)
        photo=PdfImage(str(photo_path),width=width*scale,height=height*scale)
        caption=safe_paragraph(f"VEHICLE PHOTO — {metadata.get('vehicle_photo_filename') or 'Vehicle image'}",label_style)
        photo_panel=Table([[caption,photo]],colWidths=[letter[0]-1.1*inch-1.5*inch,1.5*inch],hAlign="LEFT")
        photo_panel.setStyle(TableStyle([("BOX",(0,0),(-1,-1),0.65,border),("BACKGROUND",(0,0),(-1,-1),pale),("VALIGN",(0,0),(-1,-1),"MIDDLE"),("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),7),("BOTTOMPADDING",(0,0),(-1,-1),7)]))
    story.extend([metadata_table])
    if photo_panel is not None: story.extend([Spacer(1,1),photo_panel])
    story.extend([section_heading("Vehicle result"),result_card,section_heading("Vibration summary"),sample_card,section_heading("Interpretation & recommendation"),Spacer(1,6),Paragraph("This report summarizes a preliminary comparison of the uploaded vibration recording with labelled engine references saved in Training Data. Reference coverage is limited; treat the result as an initial indicator and confirm the suspected condition through inspection and appropriately labelled test data.",body_style),Paragraph("This report records a software estimate only. It is not a certified vehicle inspection, safety clearance, or definitive diagnosis.",body_style)])
    def draw_footer(pdf_canvas,doc):
        pdf_canvas.saveState();pdf_canvas.setStrokeColor(border);pdf_canvas.setLineWidth(0.6);pdf_canvas.line(doc.leftMargin,0.53*inch,letter[0]-doc.rightMargin,0.53*inch)
        pdf_canvas.setFont("Helvetica",6.5);pdf_canvas.setFillColor(muted);pdf_canvas.drawString(doc.leftMargin,0.35*inch,f"Generated locally by NPMU Predictive Engine Intelligence - Report ID: {report_id}");pdf_canvas.restoreState()
    doc=SimpleDocTemplate(str(path),pagesize=letter,rightMargin=0.55*inch,leftMargin=0.55*inch,topMargin=0.48*inch,bottomMargin=0.72*inch,title="Engine Health Monitoring Report",author="NPMU Predictive Engine Intelligence")
    doc.build(story,onFirstPage=draw_footer,onLaterPages=draw_footer)
    return FileResponse(path,media_type="application/pdf",filename=f"npmu_report_{report_id}.pdf")


@app.get("/api/dashboard/summary")
def dashboard_summary():
    with Session() as s:
        return {"parameters":len(list(s.scalars(select(Parameter).where(Parameter.enabled.is_(True))))),"machines":len(list(s.scalars(select(Machine).where(Machine.enabled.is_(True))))),"datasets":len(list(s.scalars(select(Dataset)))),"predictions":len(list(s.scalars(select(Prediction)))),"unknown_recordings":len(list(s.scalars(select(UnknownRecording).where(UnknownRecording.status=="needs_review")))),"models":len(list(s.scalars(select(ModelVersion))))}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    dashboard_path=BASE.parent/"npmu_predictive_engine_intelligence_dashboard (1).html"
    if not dashboard_path.is_file(): raise HTTPException(404,"Dashboard file not found.")
    return FileResponse(dashboard_path,media_type="text/html")


@app.get("/dashboard-api.js")
def dashboard_client():
    script_path=BASE.parent/"dashboard-api.js"
    if not script_path.is_file(): raise HTTPException(404,"Dashboard client file not found.")
    return FileResponse(script_path,media_type="text/javascript")


