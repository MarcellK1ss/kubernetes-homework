import os
import socket
import time
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from flask import Flask, jsonify, request

app = Flask(__name__)

APP_VERSION = os.getenv("APP_VERSION", "2.0")
APP_MESSAGE = os.getenv("APP_MESSAGE", "Hello from Python v2.0!")


def calculate_primes(duration_seconds: float) -> int:
    """CPU-intenzív prímszámkeresés a megadott ideig."""
    end_time = time.time() + duration_seconds
    count = 0
    num = 2
    while time.time() < end_time:
        is_prime = True
        limit = int(math.isqrt(num))
        for i in range(2, limit + 1):
            if num % i == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1
    return count


@app.route("/api/message", methods=["GET"])
def api_message():
    return jsonify({
        "message": APP_MESSAGE,
        "application": "Kubernetes homework"
    })


@app.route("/api/info", methods=["GET"])
def api_info():
    return jsonify({
        "hostname": socket.gethostname(),
        "version": APP_VERSION
    })


@app.route("/api/compute", methods=["GET"])
def api_compute():
    try:
        seconds = float(request.args.get("seconds", 5))
    except ValueError:
        seconds = 5.0

    seconds = max(0.1, min(seconds, 15.0))

    start = time.time()
    result = calculate_primes(seconds)
    elapsed = round(time.time() - start, 2)

    return jsonify({
        "hostname": socket.gethostname(),
        "execution_time": elapsed,
        "calculation": "prime numbers",
        "result": result
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


def send_single_request(url: str, duration: int, req_id: int) -> str:
    try:
        resp = requests.get(
            f"{url}/api/compute",
            params={"seconds": duration},
            timeout=30
        )
        return f"[req #{req_id}] HTTP {resp.status_code} -> {resp.text.strip()}"
    except Exception as exc:
        return f"[req #{req_id}] ERROR -> {exc}"


def run_load_generator():
    backend_url = os.getenv("BACKEND_URL")
    request_interval = float(os.getenv("REQUEST_INTERVAL", "1"))
    compute_duration = int(os.getenv("COMPUTE_DURATION", "5"))
    concurrent_requests = int(os.getenv("CONCURRENT_REQUESTS", "3"))

    if not backend_url:
        raise RuntimeError("BACKEND_URL environment variable must be set!")

    print(
        f"Starting load-generator: BACKEND_URL={backend_url}, "
        f"REQUEST_INTERVAL={request_interval}s, "
        f"COMPUTE_DURATION={compute_duration}s, "
        f"CONCURRENT_REQUESTS={concurrent_requests}",
        flush=True
    )

    batch = 0
    while True:
        batch += 1
        print(f"--- Batch #{batch} starting ---", flush=True)
        with ThreadPoolExecutor(max_workers=concurrent_requests) as executor:
            futures = [
                executor.submit(send_single_request, backend_url, compute_duration, i + 1)
                for i in range(concurrent_requests)
            ]
            for future in as_completed(futures):
                print(future.result(), flush=True)

        print(f"Batch #{batch} done. Sleeping {request_interval}s...", flush=True)
        time.sleep(request_interval)


if __name__ == "__main__":
    mode = os.getenv("APP_MODE", "server").strip().lower()
    if mode == "load-generator":
        run_load_generator()
    elif mode == "server":
        app.run(host="0.0.0.0", port=5000, threaded=True)
    else:
        raise ValueError(f"Unknown APP_MODE: {mode}")
