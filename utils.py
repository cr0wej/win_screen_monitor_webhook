\
import hmac, hashlib, time, json, logging, os
from logging.handlers import RotatingFileHandler
import requests

def setup_logger(log_file: str, max_bytes: int = 1_048_576, backup_count: int = 14) -> logging.Logger:
    logger = logging.getLogger("screen_monitor")
    logger.setLevel(logging.INFO)
    # Avoid duplicate handlers when reloaded
    if not logger.handlers:
        os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)
        handler = RotatingFileHandler(log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8")
        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
        # Also echo to console
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        logger.addHandler(console)
    return logger

def hmac_sign(secret: str, payload: dict, timestamp: str) -> str:
    msg = f"{timestamp}.{json.dumps(payload, separators=(',', ':'), sort_keys=True)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()

def send_webhook(cfg: dict, event: dict, logger: logging.Logger):
    if not cfg.get("enabled"):
        return
    url = cfg.get("url")
    timeout = cfg.get("timeout_seconds", 6)
    verify = cfg.get("verify_tls", True)
    retries = int(cfg.get("retries", 3))
    backoff = float(cfg.get("backoff_seconds", 2))
    method = (cfg.get("method") or "POST").upper()
    extra_json = cfg.get("extra_json") or {}

    payload = {"event": event, **extra_json}
    headers = {"Content-Type": "application/json"}

    # HMAC signing
    secret = cfg.get("hmac_secret")
    if secret:
        ts = str(int(time.time()))
        sig = hmac_sign(secret, payload, ts)
        headers[cfg.get("hmac_header", "X-Signature")] = sig
        headers[cfg.get("timestamp_header", "X-Timestamp")] = ts

    for attempt in range(1, retries + 1):
        try:
            if method == "POST":
                r = requests.post(url, json=payload, timeout=timeout, verify=verify, headers=headers)
            elif method == "PUT":
                r = requests.put(url, json=payload, timeout=timeout, verify=verify, headers=headers)
            else:
                r = requests.request(method, url, json=payload, timeout=timeout, verify=verify, headers=headers)
            if 200 <= r.status_code < 300:
                logger.info(f"Webhook delivered: {r.status_code}")
                return
            else:
                logger.warning(f"Webhook failed (status {r.status_code}): {r.text}")
        except Exception as e:
            logger.error(f"Webhook error: {e}")
        time.sleep(backoff)
    logger.error("Webhook delivery exhausted retries.")
