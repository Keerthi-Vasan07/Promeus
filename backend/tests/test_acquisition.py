import math

from backend.acquisition.manual import validate_manual
from backend.api.acquisition_routes import _decode, _mapping_check
from backend.acquisition.plc.registry import compatibility
from backend.acquisition.plc.modbus_tcp import ModbusTCP
import struct


def telemetry():
    return {"samples":[0.01*math.sin(i) for i in range(128)],"rpm":1480,"rpm_trend":0,"current_a":6,"temperature_c":52,"load_pct":58}


def test_manual_validation_requires_exact_window_and_finite_values():
    assert validate_manual(telemetry())["source"] == "manual"
    for count in (127,129):
        data=telemetry(); data["samples"]=(data["samples"][:127] if count == 127 else data["samples"]+[0.0])
        try: validate_manual(data); assert False
        except ValueError as e: assert "exactly 128" in str(e)
    data=telemetry(); data["rpm"]=float("nan")
    try: validate_manual(data); assert False
    except ValueError as e: assert "finite" in str(e)


def test_mapping_rejects_incomplete_or_wrong_sample_interval():
    mapping={k:{"table":"holding","address":i,"type":"UINT16","scale":1,"offset":0} for i,k in enumerate(("rpm","rpm_trend","current_a","temperature_c","load_pct"))}
    mapping["samples"]={"table":"holding","address":100,"count":128,"interval_ms":1}
    _mapping_check(mapping)
    mapping["samples"]["interval_ms"]=10
    try: _mapping_check(mapping); assert False
    except ValueError as e: assert "1 kHz" in str(e)


def test_register_decode_signed_scaling_byte_and_word_order():
    assert _decode([0xffff],{"type":"INT16","scale":0.5,"offset":1}) == 0.5
    assert _decode([0x3412],{"type":"UINT16","byte_order":"little","scale":1,"offset":0}) == 0x1234
    # FLOAT32 1.0 encoded as 0x3f80, 0x0000
    assert _decode([0x3f80,0],{"type":"FLOAT32","scale":1,"offset":0}) == 1.0
    assert _decode([0x0000,0x3f80],{"type":"FLOAT32","word_order":"little","scale":1,"offset":0}) == 1.0


def test_delta_profile_is_explicitly_unverified_and_only_modbus_tcp_implemented():
    cap=compatibility("Delta","DVP-14SS2","modbus_tcp","ethernet")
    assert cap["supported"] and not cap["verified_for_model"]
    assert not compatibility("Delta","DVP-14SS2","delta","ethernet")["supported"]


class MockSocket:
    def __init__(self, response): self.response=response; self.closed=False; self.sent=b""
    def settimeout(self, _): pass
    def sendall(self, data): self.sent=data
    def recv(self, n):
        value=self.response[:n]; self.response=self.response[n:]; return value
    def close(self): self.closed=True


def test_modbus_tcp_successful_mock_register_read_and_cleanup(monkeypatch):
    payload=struct.pack(">BBHH",3,4,123,456)
    sock=MockSocket(struct.pack(">HHHB",1,0,len(payload)+1,1)+payload)
    monkeypatch.setattr("backend.acquisition.plc.modbus_tcp.socket.create_connection",lambda *a,**k:sock)
    client=ModbusTCP("127.0.0.1",502,1,0.2); client.connect()
    assert client.read_holding(4,2)==[123,456]
    client.disconnect(); assert sock.closed
    assert sock.sent[7]==3  # Function 03 only; the client has no write operation.


def test_modbus_tcp_mock_timeout_does_not_report_connected(monkeypatch):
    def timeout(*_a,**_k): raise TimeoutError("mock timeout")
    monkeypatch.setattr("backend.acquisition.plc.modbus_tcp.socket.create_connection",timeout)
    client=ModbusTCP("127.0.0.1",502,1,0.1)
    try: client.connect(); assert False
    except TimeoutError: assert client.sock is None


def test_manual_endpoint_uses_same_pipeline_and_persists_source(client):
    response=client.post("/api/acquisition/manual/infer",json={**telemetry(),"phase":"steady"})
    assert response.status_code==200, response.text
    event=response.json()["event"]
    assert event["source"]=="manual" and event["is_simulated"] is False
    assert len(event["samples"])==128 and event["features"] and response.json()["decision"]


def test_manual_endpoint_rejects_wrong_vibration_count(client):
    data=telemetry(); data["samples"]=data["samples"][:127]
    assert client.post("/api/acquisition/manual/infer",json=data).status_code==422


def test_mock_plc_window_uses_shared_pipeline_and_snapshots_mapping(client, monkeypatch):
    config={"manufacturer":"Delta","model":"DVP-14SS2","protocol":"modbus_tcp","connection":"ethernet","host":"127.0.0.1","port":502,"unit_id":1,"timeout_s":1,"poll_interval_s":1}
    assert client.put("/api/acquisition/plc/config",json=config).status_code==200
    mapping={k:{"table":"holding","address":i,"type":"UINT16","scale":1,"offset":0} for i,k in enumerate(("rpm","rpm_trend","current_a","temperature_c","load_pct"))}
    mapping["samples"]={"table":"holding","address":100,"count":128,"interval_ms":1,"type":"INT16","scale":1,"offset":0}
    assert client.put("/api/acquisition/plc/mapping",json={"mapping":mapping}).status_code==200
    monkeypatch.setattr("backend.api.acquisition_routes._read_window",lambda *_:{**telemetry(),"source":"plc"})
    response=client.post("/api/acquisition/plc/read")
    assert response.status_code==200, response.text
    event=response.json()["event"]
    assert event["source"]=="plc" and event["is_simulated"] is False
    assert event["source_metadata"]["model"]=="DVP-14SS2"
    assert event["source_metadata"]["protocol"]=="modbus_tcp"
    assert event["source_metadata"]["mapping"]==mapping
    assert client.post("/api/acquisition/plc/read").json()["duplicate"] is True
