"""Declared capabilities. Unverified vendor/model combinations remain disabled."""
MANUFACTURERS = ["Delta", "Siemens", "Mitsubishi", "Allen-Bradley / Rockwell", "Schneider Electric", "Omron", "Other / Custom"]
PROFILES = {"Delta|DVP-14SS2": {"verified": False, "protocols": [], "note": "Model profile only. No protocol/model pairing is verified here; configure and confirm against the PLC program and hardware documentation."}}
PROTOCOLS = {
    "modbus_tcp": {"label": "Modbus TCP", "implemented": True, "transport": "Ethernet", "note": "Read-only holding-register reads; PLC must expose a configured Modbus map."},
    "modbus_rtu": {"label": "Modbus RTU", "implemented": False, "transport": "RS-232 / RS-485 / serial", "note": "Adapter not installed; unsupported in this build."},
    "serial": {"label": "Serial communication", "implemented": False, "transport": "USB-to-serial / RS-232 / RS-485 / COM", "note": "Vendor framing is model-specific and is not implemented."},
    "delta": {"label": "Delta-compatible protocol", "implemented": False, "transport": "Model-specific", "note": "Not verified or implemented for DVP-14SS2."},
    "s7": {"label": "Siemens S7", "implemented": False, "transport": "Ethernet", "note": "Future adapter."},
    "ethernet_ip": {"label": "EtherNet/IP", "implemented": False, "transport": "Ethernet", "note": "Future adapter."},
    "opc_ua": {"label": "OPC UA", "implemented": False, "transport": "Ethernet", "note": "Future adapter."},
}

def compatibility(manufacturer: str, model: str, protocol: str, connection: str) -> dict:
    proto = PROTOCOLS.get(protocol)
    profile = PROFILES.get(f"{manufacturer}|{model}")
    supported = bool(proto and proto["implemented"] and ((protocol == "modbus_tcp" and connection == "ethernet") or (protocol not in ("modbus_tcp",) and proto["implemented"])))
    verified = bool(profile and profile["verified"] and protocol in profile["protocols"])
    return {"supported": supported, "verified_for_model": verified, "status": "supported_unverified_model" if supported else "unsupported", "note": proto["note"] if proto else "Unknown protocol"}
