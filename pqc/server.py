"""Localhost HTTP receiver server demonstrating ML-KEM-768 decapsulation and ML-DSA-65 verification."""
import argparse
import base64
import hashlib
import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from cryptography.exceptions import InvalidTag

from .kem import KEM_ALGORITHM, generate_keypair as kem_keygen
from .manifest import open_manifest_with_details, _unb64
from .signatures import SIG_ALGORITHM


class ReceiverState:
    """In-memory state for the manifest receiver server."""

    def __init__(self, kem_public_key: bytes, kem_secret_key: bytes,
                 trusted_senders: dict[str, bytes]):
        self.kem_public_key = kem_public_key
        self.kem_secret_key = kem_secret_key
        self.trusted_senders = dict(trusted_senders)
        self.received_logs: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    @property
    def kem_public_fingerprint(self) -> str:
        return hashlib.sha256(self.kem_public_key).hexdigest()


class _ManifestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        # Suppress noisy default stderr request logging during tests/demos.
        pass

    def _send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        state: ReceiverState = self.server.receiver_state  # type: ignore[attr-defined]
        if self.path == "/health":
            self._send_json(200, {
                "status": "ok",
                "kem_algorithm": KEM_ALGORITHM,
                "sig_algorithm": SIG_ALGORITHM,
                "trusted_senders": sorted(state.trusted_senders.keys()),
            })
            return

        if self.path == "/public-key":
            self._send_json(200, {
                "kem_algorithm": KEM_ALGORITHM,
                "kem_public_key_b64": base64.b64encode(state.kem_public_key).decode("ascii"),
                "kem_public_key_bytes": len(state.kem_public_key),
                "kem_public_fingerprint": state.kem_public_fingerprint,
            })
            return

        self._send_json(404, {"error": f"Unknown path: {self.path}"})

    def do_POST(self):
        state: ReceiverState = self.server.receiver_state  # type: ignore[attr-defined]
        if self.path != "/submit-manifest":
            self._send_json(404, {"error": f"Unknown path: {self.path}"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        t_start = time.perf_counter_ns()
        try:
            payload = json.loads(raw_body.decode("utf-8"))
            sender_id = payload.get("sender_id", "default")
            envelope = payload.get("envelope") if isinstance(payload.get("envelope"), dict) else payload
        except Exception as exc:
            self._send_json(400, {
                "accepted": False,
                "stage": "parse_request",
                "error": f"Malformed JSON payload: {exc}",
            })
            return

        sender_pk = state.trusted_senders.get(sender_id)
        if sender_pk is None:
            self._send_json(403, {
                "accepted": False,
                "stage": "sender_lookup",
                "error": f"Untrusted or unknown sender_id: {sender_id}",
            })
            return

        try:
            manifest, details = open_manifest_with_details(
                envelope, state.kem_secret_key, sender_pk
            )
        except ValueError as exc:
            msg = str(exc)
            stage = "mldsa_verify" if "signature verification" in msg.lower() else "envelope_validate"
            elapsed_ms = (time.perf_counter_ns() - t_start) / 1e6
            record = {
                "accepted": False,
                "sender_id": sender_id,
                "stage": stage,
                "error": msg,
                "envelope_wire_bytes": len(raw_body),
                "server_total_ms": round(elapsed_ms, 4),
            }
            with state.lock:
                state.received_logs.append(record)
            self._send_json(403, record)
            return
        except InvalidTag as exc:
            elapsed_ms = (time.perf_counter_ns() - t_start) / 1e6
            record = {
                "accepted": False,
                "sender_id": sender_id,
                "stage": "aes_gcm_decrypt",
                "error": f"AES-GCM authentication failed: {exc}",
                "envelope_wire_bytes": len(raw_body),
                "server_total_ms": round(elapsed_ms, 4),
            }
            with state.lock:
                state.received_logs.append(record)
            self._send_json(400, record)
            return
        except Exception as exc:
            elapsed_ms = (time.perf_counter_ns() - t_start) / 1e6
            record = {
                "accepted": False,
                "sender_id": sender_id,
                "stage": "open_manifest",
                "error": str(exc),
                "envelope_wire_bytes": len(raw_body),
                "server_total_ms": round(elapsed_ms, 4),
            }
            with state.lock:
                state.received_logs.append(record)
            self._send_json(400, record)
            return

        elapsed_ms = (time.perf_counter_ns() - t_start) / 1e6
        record = {
            "accepted": True,
            "sender_id": sender_id,
            "stage": "verified_and_decrypted",
            "container_id": manifest.get("container", {}).get("container_id"),
            "placements_count": len(manifest.get("placements", [])),
            "envelope_wire_bytes": len(raw_body),
            "server_total_ms": round(elapsed_ms, 4),
            "details": details,
            "manifest": manifest,
        }
        with state.lock:
            state.received_logs.append(record)
        self._send_json(200, record)


class ManifestReceiverServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], receiver_state: ReceiverState):
        self.receiver_state = receiver_state
        super().__init__(server_address, _ManifestHandler)


@contextmanager
def running_server(trusted_senders: dict[str, bytes],
                   kem_keypair: tuple[bytes, bytes] | None = None,
                   host: str = "127.0.0.1", port: int = 0):
    """Context manager starting a background manifest receiver server on localhost."""
    kem_pk, kem_sk = kem_keypair if kem_keypair is not None else kem_keygen()
    state = ReceiverState(kem_pk, kem_sk, trusted_senders)
    server = ManifestReceiverServer((host, port), state)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        actual_host, actual_port = server.server_address
        yield server, f"http://{actual_host}:{actual_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def main():
    parser = argparse.ArgumentParser(description="CargoOpt3D PQC manifest receiver server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--keys", default="pqc_keys", help="Directory containing key files")
    args = parser.parse_args()

    from .key_store import load_key
    kem_pk = load_key(args.keys, "recipient_kem_public.b64")
    kem_sk = load_key(args.keys, "recipient_kem_secret.b64")
    sender_pk = load_key(args.keys, "sender_mldsa_public.b64")

    state = ReceiverState(kem_pk, kem_sk, {"cargoopt3d-dispatcher": sender_pk, "default": sender_pk})
    server = ManifestReceiverServer((args.host, args.port), state)
    print(f"ManifestReceiverServer listening on http://{args.host}:{args.port}")
    print(f"ML-KEM-768 public fingerprint: {state.kem_public_fingerprint}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down receiver server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
