"""Manual input and read-only PLC acquisition endpoints."""
from __future__ import annotations
import asyncio, struct, hashlib, json, math, ipaddress
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi import Request
from sqlalchemy import select
from backend.api.schemas import ManualTelemetryIn, PLCConfigIn, PLCMappingIn
from backend.acquisition.manual import validate_manual
from backend.acquisition.plc.registry import MANUFACTURERS, PROFILES, PROTOCOLS, compatibility
from backend.acquisition.plc.modbus_tcp import ModbusTCP
from backend.database.models import AcquisitionProfile
from backend.services.context import AppContext
from backend.services.ingest import event_dict, ingest_external
from backend.services.audit import audit

router = APIRouter(prefix="/acquisition", tags=["acquisition"])
FIELDS = ("rpm", "rpm_trend", "current_a", "temperature_c", "load_pct")
TYPES = {"INT16":1,"UINT16":1,"INT32":2,"UINT32":2,"FLOAT32":2}

def ctx(request: Request) -> AppContext: return request.app.state.ctx

def _profile(c: AppContext):
    with c.db.session() as s:
        return s.execute(select(AcquisitionProfile).where(AcquisitionProfile.name == "default")).scalar_one_or_none()

def _json_profile(c: AppContext):
    p = _profile(c)
    return {"config": p.config if p else {}, "mapping": p.mapping if p else {}, "status": c.extras.get("plc_status", {"connected":False,"last_error":None,"last_successful_read":None})}

def _audit(c: AppContext, action: str, message: str, details: dict | None = None):
    with c.db.session() as s: audit(s,"acquisition",action,"plc",None,message,details)

def _check_config(data):
    if data.get("protocol") != "modbus_tcp" or data.get("connection") != "ethernet":
        raise ValueError("Only Modbus TCP over Ethernet is implemented in this build")
    if not data.get("host") or not data.get("port"): raise ValueError("PLC IP address and port are required")
    try: ipaddress.ip_address(data["host"])
    except ValueError: raise ValueError("Enter a valid PLC IPv4 or IPv6 address")
    cap = compatibility(data["manufacturer"],data["model"],data["protocol"],data["connection"])
    if not cap["supported"]: raise ValueError(cap["note"])

def _mapping_check(mapping):
    for field in FIELDS:
        m=mapping.get(field)
        if not isinstance(m,dict) or m.get("table") not in ("holding",): raise ValueError(f"{field}: configure a holding-register mapping")
        if m.get("type") not in TYPES: raise ValueError(f"{field}: unsupported register type")
        if type(m.get("address")) is not int or not 0 <= m["address"] <= 65535-TYPES[m["type"]]+1: raise ValueError(f"{field}: invalid register address")
        if m.get("byte_order","big") not in ("big","little") or m.get("word_order","big") not in ("big","little"): raise ValueError(f"{field}: byte and word order must be big or little endian")
        if any(not isinstance(m.get(k,default),(int,float)) or not math.isfinite(m.get(k,default)) for k,default in (("scale",1),("offset",0))): raise ValueError(f"{field}: scale and offset must be finite numbers")
    v=mapping.get("samples")
    sample_type=v.get("type","UINT16") if isinstance(v,dict) else "UINT16"
    if not isinstance(v,dict) or v.get("table") != "holding" or type(v.get("address")) is not int or v.get("count") != 128 or sample_type not in TYPES or not 0 <= v["address"] <= 65536-128*TYPES.get(sample_type,1) or v.get("interval_ms") != 1:
        raise ValueError("samples: map 128 contiguous holding registers sampled at 1 ms (1 kHz)")
    if v.get("byte_order","big") not in ("big","little") or v.get("word_order","big") not in ("big","little") or any(not isinstance(v.get(k,default),(int,float)) or not math.isfinite(v.get(k,default)) for k,default in (("scale",1),("offset",0))):
        raise ValueError("samples: scale, offset, byte order or word order is invalid")

def _decode(regs, m):
    typ=m["type"]; vals=regs[:]
    if m.get("word_order","big")=="little" and len(vals)>1: vals.reverse()
    raw=struct.pack(">"+"H"*len(vals),*vals)
    if m.get("byte_order","big")=="little": raw=b"".join(raw[i:i+2][::-1] for i in range(0,len(raw),2))
    if typ=="INT16": n=struct.unpack(">h",raw[:2])[0]
    elif typ=="UINT16": n=struct.unpack(">H",raw[:2])[0]
    elif typ=="INT32": n=struct.unpack(">i",raw[:4])[0]
    elif typ=="UINT32": n=struct.unpack(">I",raw[:4])[0]
    else: n=struct.unpack(">f",raw[:4])[0]
    return float(n)*float(m.get("scale",1))+float(m.get("offset",0))

def _read_window(config, mapping):
    client=ModbusTCP(config["host"],int(config["port"]),int(config.get("unit_id",1)),float(config.get("timeout_s",2)))
    try:
        client.connect()
        result={}
        for f in FIELDS:
            m=mapping[f]
            words=client.read_holding(m["address"],TYPES[m["type"]])
            result[f]=_decode(words,m)
        v=mapping["samples"]
        width=TYPES.get(v.get("type","UINT16"),1)
        raw_samples=client.read_sequence(v["address"],128*width)
        samples=[_decode(raw_samples[i*width:(i+1)*width],v) for i in range(128)]
        return {**result,"samples":samples,"source":"plc","is_simulated":False,"decide":True}
    finally: client.disconnect()

@router.get("/capabilities")
def capabilities(): return {"manufacturers":MANUFACTURERS,"profiles":PROFILES,"protocols":PROTOCOLS,"connections":["ethernet","usb","rs232","rs485","serial_com"],"types":list(TYPES)}

@router.get("/plc/config")
def get_config(c:AppContext=Depends(ctx)): return _json_profile(c)

@router.put("/plc/config")
def save_config(body:PLCConfigIn,c:AppContext=Depends(ctx)):
    data=body.model_dump(); _check_config(data)
    with c.db.session() as s:
        p=s.execute(select(AcquisitionProfile).where(AcquisitionProfile.name=="default")).scalar_one_or_none()
        if p is None: p=AcquisitionProfile(name="default",config=data,mapping={}); s.add(p)
        else: p.config=data
    c.extras["plc_status"]={"connected":False,"last_error":None,"last_successful_read":None}
    _audit(c,"plc.config_saved","PLC connection configuration saved",{"manufacturer":data["manufacturer"],"model":data["model"],"protocol":data["protocol"],"connection":data["connection"]})
    return _json_profile(c)

@router.put("/plc/mapping")
def save_mapping(body:PLCMappingIn,c:AppContext=Depends(ctx)):
    _mapping_check(body.mapping)
    with c.db.session() as s:
        p=s.execute(select(AcquisitionProfile).where(AcquisitionProfile.name=="default")).scalar_one_or_none()
        if p is None: raise ValueError("Save PLC connection configuration first")
        p.mapping=body.mapping
    _audit(c,"plc.mapping_saved","PLC register mapping saved",{"fields":sorted(body.mapping)})
    return {"mapping":body.mapping,"valid":True}

@router.post("/plc/test")
async def test_connection(c:AppContext=Depends(ctx)):
    p=_json_profile(c); _check_config(p["config"])
    _mapping_check(p["mapping"])
    def test():
        client=ModbusTCP(p["config"]["host"],int(p["config"]["port"]),int(p["config"].get("unit_id",1)),float(p["config"].get("timeout_s",2)))
        try: client.connect(); return client.read_holding(p["mapping"]["rpm"]["address"],1)
        finally: client.disconnect()
    try:
        regs=await asyncio.to_thread(test); c.extras["plc_status"]={"connected":True,"last_error":None,"last_successful_read":datetime.now(timezone.utc).isoformat(),"device_info":"Modbus responded; device identity is not available through this register read"}
        _audit(c,"plc.connected","Modbus TCP read test succeeded",{"protocol":p["config"]["protocol"],"connection":p["config"]["connection"],"host":p["config"]["host"]})
        return {"status":c.extras["plc_status"],"probe":"configured RPM holding register read","register_value":regs[0]}
    except Exception as e:
        prev=c.extras.get("plc_status",{})
        c.extras["plc_status"]={"connected":False,"last_error":str(e),"last_successful_read":p["status"].get("last_successful_read")}
        if prev.get("last_error") != str(e): _audit(c,"plc.communication_error","PLC connection test failed",{"error":str(e)})
        raise ValueError(f"PLC communication test failed: {e}")

@router.post("/plc/device-info")
async def device_info(c:AppContext=Depends(ctx)):
    """Modbus has no standard identity response in this adapter; verify a configured register read instead."""
    p=_json_profile(c); _check_config(p["config"]); _mapping_check(p["mapping"])
    try:
        values=await asyncio.to_thread(_read_window,p["config"],p["mapping"])
        c.extras["plc_status"]={"connected":True,"last_error":None,"last_successful_read":datetime.now(timezone.utc).isoformat(),"device_info":"Identity unavailable through this Modbus adapter"}
        return {"identity_available":False,"message":"This Modbus adapter does not implement a vendor device-identity request. Configured sensor registers responded.","sample_registers_read":len(values["samples"])}
    except Exception as e:
        c.extras["plc_status"]={"connected":False,"last_error":str(e),"last_successful_read":p["status"].get("last_successful_read")}
        raise ValueError(f"Device register read failed: {e}")

@router.post("/plc/disconnect")
def disconnect(c:AppContext=Depends(ctx)):
    task=c.extras.pop("plc_task",None)
    if task: task.cancel()
    c.extras["plc_status"]={"connected":False,"last_error":None,"last_successful_read":c.extras.get("plc_status",{}).get("last_successful_read")}
    _audit(c,"plc.disconnected","PLC acquisition disconnected")
    return c.extras["plc_status"]

@router.post("/plc/read")
async def read_once(c:AppContext=Depends(ctx)):
    p=_json_profile(c); _check_config(p["config"]); _mapping_check(p["mapping"])
    try: data=await asyncio.to_thread(_read_window,p["config"],p["mapping"])
    except Exception as e:
        prev=c.extras.get("plc_status",{})
        c.extras["plc_status"]={"connected":False,"last_error":str(e),"last_successful_read":p["status"].get("last_successful_read")}
        if prev.get("last_error") != str(e): _audit(c,"plc.communication_error","PLC register read failed",{"error":str(e)})
        raise ValueError(f"PLC read failed: {e}")
    data=validate_manual(data)
    config=p["config"]
    data["source_metadata"]={"manufacturer":config["manufacturer"],"model":config["model"],"protocol":config["protocol"],"connection":config["connection"],"host":config["host"],"port":config["port"],"unit_id":config.get("unit_id"),"mapping":p["mapping"]}
    digest=hashlib.sha256(json.dumps({k:data[k] for k in ("rpm","rpm_trend","current_a","temperature_c","load_pct","samples")},separators=(",",":"),sort_keys=True).encode()).hexdigest()
    if c.extras.get("plc_last_window_hash")==digest:
        return {"event":None,"decision":None,"duplicate":True,"message":"Identical PLC sensor window skipped; no second inference was recorded."}
    with c.db.session() as s:
        ev=ingest_external(c,s,data); decision=c.agent.decide(s,ev); payload={"event":event_dict(ev,True),"decision":decision}
    c.extras["plc_last_window_hash"]=digest
    c.hub.publish({"type":"telemetry","data":payload})
    c.extras["plc_status"]={"connected":True,"last_error":None,"last_successful_read":datetime.now(timezone.utc).isoformat()}
    return payload

@router.post("/plc/acquisition/{action}")
async def acquisition(action:str,c:AppContext=Depends(ctx)):
    if action not in ("start","stop","pause","resume"): raise ValueError("Unknown acquisition action")
    task=c.extras.get("plc_task")
    if action=="stop": return disconnect(c)
    if action=="pause": c.extras["plc_paused"]=True; return {"running":bool(task),"paused":True}
    if action=="resume": c.extras["plc_paused"]=False; return {"running":bool(task),"paused":False}
    if task and not task.done(): return {"running":True,"paused":False}
    p=_json_profile(c); _check_config(p["config"]); _mapping_check(p["mapping"])
    async def poll():
        while True:
            if not c.extras.get("plc_paused"):
                try: await read_once(c)
                except Exception: pass
            await asyncio.sleep(float(p["config"].get("poll_interval_s",1)))
    c.extras["plc_task"]=asyncio.create_task(poll())
    return {"running":True,"paused":False}

@router.post("/manual/infer")
def manual_infer(body:ManualTelemetryIn,c:AppContext=Depends(ctx)):
    p=validate_manual({**body.model_dump(exclude={"phase"}),"source":"manual","is_simulated":False,"decide":True})
    p["scenario"]=f"manual_{body.phase}"
    with c.db.session() as s:
        ev=ingest_external(c,s,p); decision=c.agent.decide(s,ev); payload={"event":event_dict(ev,True),"decision":decision}
    c.hub.publish({"type":"telemetry","data":payload})
    return payload
