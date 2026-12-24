"""Minimal Modbus TCP client implementing only function 03 (read holding registers)."""
from __future__ import annotations
import socket, struct, itertools

class ModbusTCP:
    def __init__(self, host: str, port: int, unit_id: int, timeout: float):
        self.host, self.port, self.unit_id, self.timeout = host, port, unit_id, timeout
        self.sock = None
        self._tid = itertools.count(1)

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)

    def disconnect(self):
        if self.sock:
            self.sock.close(); self.sock = None

    def _recv(self, n):
        parts = []
        while n:
            data = self.sock.recv(n)
            if not data: raise ConnectionError("PLC closed the connection")
            parts.append(data); n -= len(data)
        return b"".join(parts)

    def read_holding(self, address: int, count: int) -> list[int]:
        if not self.sock: raise ConnectionError("Not connected")
        if address < 0 or address > 65535 or count < 1 or count > 125 or address + count > 65536:
            raise ValueError("Modbus address/count outside protocol limits")
        tid = next(self._tid) & 0xffff
        pdu = struct.pack(">BHH", 3, address, count)
        self.sock.sendall(struct.pack(">HHHB", tid, 0, len(pdu)+1, self.unit_id) + pdu)
        header = self._recv(7)
        r_tid, proto, length, unit = struct.unpack(">HHHB", header)
        if r_tid != tid or proto != 0 or unit != self.unit_id: raise ValueError("Invalid Modbus response header")
        pdu = self._recv(length - 1)
        if not pdu: raise ValueError("Empty Modbus response")
        if pdu[0] & 0x80: raise ValueError(f"Modbus exception code {pdu[1] if len(pdu)>1 else 'unknown'}")
        if pdu[0] != 3 or len(pdu) < 2 or pdu[1] != count * 2 or len(pdu) != 2 + count * 2:
            raise ValueError("Unexpected Modbus register response")
        return list(struct.unpack(">" + "H" * count, pdu[2:]))

    def read_sequence(self, address: int, count: int) -> list[int]:
        values = []
        while count:
            n = min(count, 125)
            values.extend(self.read_holding(address, n))
            address += n; count -= n
        return values
