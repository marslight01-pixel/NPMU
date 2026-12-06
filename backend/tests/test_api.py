import sys
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from openpyxl import Workbook
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main
from app.main import app, MachineIn, ParameterIn, StatusIn, create_parameter, delete_parameter, features, get_parameters, health, machine_match, process, register_machine, set_machine_status, set_parameter_status, read_saved_signal_recordings, save_vehicle_photo


def test_health_and_seed_parameter():
    assert health()["status"] == "ok"
    assert len(app.routes) >= 15
    assert any(p["name"] == "Lubrication" for p in get_parameters())


def test_file_processing_and_feature_extraction():
    rows = [f"{i},{i + 1},{i + 2},{i + 3},{30 + i}" for i in range(32)]
    raw = ("Time(s),X(m/s2),Y(m/s2),Z(m/s2),Temperature(C)\n" + "\n".join(rows)).encode()
    data, summary = process(raw, "sample.csv")
    assert summary["valid_rows"] == 32
    assert summary["labelled"] is False
    result = features(data)
    assert result["sample_count"] == 32
    assert result["temperature_max"] == 61


def test_multisheet_xlsx_preserves_confirmed_labels():
    book = Workbook()
    first = book.active
    first.title = "Best"
    first.append(("Condition", "X", "Y", "Z", "Temperature", "Vibration"))
    for i in range(32): first.append(("Best_Lubrication", i+1, i+2, i+3, 30+i, i+4))
    second = book.create_sheet("Fault")
    second.append(("Condition", "X", "Y", "Z", "Temperature", "Vibration"))
    for i in range(32): second.append(("Lubrication_Fault", i+5, i+6, i+7, 40+i, i+8))
    stream = BytesIO()
    book.save(stream)
    data, summary = process(stream.getvalue(), "two_conditions.xlsx")
    assert summary["labelled"] is True
    assert set(data["label"].dropna()) == {"Best_Lubrication", "Lubrication_Fault"}
    assert len(data) == 64


def test_parameter_can_be_disabled_and_reenabled():
    created = create_parameter(ParameterIn(name="Temporary bearing test", description="test"))
    parameter_id = created["id"]
    assert set_parameter_status(parameter_id, StatusIn(enabled=False))["enabled"] is False
    assert set_parameter_status(parameter_id, StatusIn(enabled=True))["enabled"] is True
    assert delete_parameter(parameter_id)["deleted"] is True


def test_machine_registry_and_unknown_rejection_without_profile():
    import uuid
    created=register_machine(MachineIn(name=f"Test engine {uuid.uuid4()}",category="engine",manufacturer="test"))
    assert created["profile_status"] == "needs_reference_recordings"
    result=machine_match({"x_rms":1.0,"y_rms":1.0,"z_rms":1.0,"magnitude_rms":1.7,"magnitude_crest_factor":2.0,"magnitude_kurtosis":1.0,"x_spectral_centroid":0.1,"y_spectral_centroid":0.2,"z_spectral_centroid":0.3},[])
    assert result["recognized"] is False
    assert result["status"] == "insufficient_machine_profile"
    set_machine_status(created["id"],type("Status",(),{"enabled":False})())


def test_fingerprint_accepts_reference_like_and_rejects_outlier_fixture():
    keys=("x_rms","y_rms","z_rms","magnitude_rms","magnitude_crest_factor","magnitude_kurtosis","x_spectral_centroid","y_spectral_centroid","z_spectral_centroid","x_dominant_frequency_cycles_sample","y_dominant_frequency_cycles_sample","z_dominant_frequency_cycles_sample")
    base={key:float(i+1) for i,key in enumerate(keys)}
    refs=[SimpleNamespace(machine_id="machine-a",features_json=json.dumps(base),sample_rate_hz=None) for _ in range(3)]
    known=machine_match(base,refs)
    assert known["recognized"] is True
    unknown=machine_match({key:value+25 for key,value in base.items()},refs)
    assert unknown["recognized"] is False
    assert unknown["status"] == "out_of_domain_signal"
    assert "non-engine vibration" in unknown["reason"]


def test_invalid_upload_rejected():
    with pytest.raises(HTTPException) as exc:
        process(b"a,b\n1,2\n", "bad.csv")
    assert exc.value.status_code == 422



def test_unlabelled_training_recording_can_be_used_as_signal_baseline(tmp_path):
    book=Workbook();sheet=book.active;sheet.append(("Time(s)","X","Y","Z"))
    for i in range(40): sheet.append((i/1000,0.2+i%3,0.1+i%4,0.3+i%5))
    source=BytesIO();book.save(source);path=tmp_path/"engine_capture.xlsx";path.write_bytes(source.getvalue())
    recording=SimpleNamespace(path=str(path),filename=path.name)
    frames=read_saved_signal_recordings(recording)
    assert len(frames)==1 and len(frames[0])==40
    assert features(frames[0])["sample_count"]==40


def test_vehicle_photo_is_validated_and_saved_as_jpeg(tmp_path,monkeypatch):
    from PIL import Image
    photo=BytesIO();Image.new("RGB",(16,12),(20,80,120)).save(photo,format="PNG")
    monkeypatch.setattr(main,"DATA",tmp_path)
    path,original_name=save_vehicle_photo(photo.getvalue(),"car.png")
    assert original_name=="car.png"
    assert Path(path).suffix==".jpg" and Path(path).is_file()
    with Image.open(path) as result: assert result.format=="JPEG" and result.size==(16,12)


def test_report_embeds_vehicle_photo_when_attached(tmp_path,monkeypatch):
    from PIL import Image
    photo=BytesIO();Image.new("RGB",(20,14),(90,40,30)).save(photo,format="PNG")
    monkeypatch.setattr(main,"DATA",tmp_path)
    photo_path,_=save_vehicle_photo(photo.getvalue(),"vehicle.png")
    parameter_id=get_parameters()[0]["id"]
    with main.Session.begin() as session:
        record=main.Prediction(parameter_id=parameter_id,filename="sample.csv",label="UNKNOWN",rejected=True,reason="test report",metadata_json=json.dumps({"vehicle_number":"TEST-1","vehicle_model":"Test Vehicle","vehicle_photo_path":photo_path,"vehicle_photo_filename":"vehicle.png"}))
        session.add(record);session.flush();record_id=record.id
    try:
        response=main.download_report(record_id)
        pdf=Path(response.path).read_bytes()
        assert response.media_type=="application/pdf"
        assert b"/Subtype /Image" in pdf
        # The vehicle thumbnail is embedded in the report's first page.
        assert pdf.count(b"/Type /Page")==2
    finally:
        with main.Session.begin() as session: session.delete(session.get(main.Prediction,record_id))
