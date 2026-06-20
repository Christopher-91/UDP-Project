import base64
import json
import time
import uuid


FILE_CHUNK_SIZE = 900


def new_id():
    return uuid.uuid4().hex


def make_packet(packet_type, **payload):
    packet = {
        "type": packet_type,
        "timestamp": time.time(),
        **payload,
    }
    return json.dumps(packet, separators=(",", ":")).encode("utf-8")


def parse_packet(data):
    return json.loads(data.decode("utf-8"))


def encode_bytes(data):
    return base64.b64encode(data).decode("ascii")


def decode_bytes(data):
    return base64.b64decode(data.encode("ascii"))
