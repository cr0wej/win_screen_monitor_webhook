\
"""
Windows Screen Monitor with multi-scale template matching + pHash fallback + optional SSIM,
webhook action with HMAC, and logging with rotation.

Usage:
    python monitor.py --config config.yaml
"""

import os, time, argparse, json
from collections import defaultdict

import numpy as np
import cv2
from mss import mss
from PIL import Image
import imagehash
import yaml

# Optional SSIM
try:
    from skimage.metrics import structural_similarity as ssim_metric
    HAVE_SSIM = True
except Exception:
    HAVE_SSIM = False

from utils import setup_logger, send_webhook

def preprocess_gray(img_gray, blur_kernel: int):
    if blur_kernel and blur_kernel >= 3 and blur_kernel % 2 == 1:
        return cv2.GaussianBlur(img_gray, (blur_kernel, blur_kernel), 0)
    return img_gray

def phash_distance(img_gray, tpl_gray):
    # Convert to PIL images for imagehash
    pil_img = Image.fromarray(img_gray)
    pil_tpl = Image.fromarray(tpl_gray)
    h_img = imagehash.phash(pil_img)
    h_tpl = imagehash.phash(pil_tpl)
    return h_img - h_tpl  # Hamming distance

def try_ssim(img_gray, tpl_gray):
    if not HAVE_SSIM:
        return None
    # SSIM expects same size; resize template to ROI size or vice versa conservatively
    if img_gray.shape != tpl_gray.shape:
        tpl_gray = cv2.resize(tpl_gray, (img_gray.shape[1], img_gray.shape[0]), interpolation=cv2.INTER_AREA)
    score = ssim_metric(img_gray, tpl_gray)
    return score

def load_templates(folder, scales, preprocess_cfg):
    templates = {}
    for fname in os.listdir(folder) if os.path.isdir(folder) else []:
        path = os.path.join(folder, fname)
        if not os.path.isfile(path):
            continue
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        img = preprocess_gray(img, preprocess_cfg.get("blur_kernel", 0))
        scaled = []
        for s in scales:
            w = max(1, int(img.shape[1] * s))
            h = max(1, int(img.shape[0] * s))
            scaled_img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
            scaled.append((s, scaled_img))
        templates[fname] = scaled
    return templates

def run_action(cfg_action, logger, template_name, score, method):
    event = {
        "template": template_name,
        "score": score,
        "method": method,
        "timestamp": int(time.time())
    }
    shell_cmd = (cfg_action.get("shell_command") or "").strip()
    if shell_cmd:
        try:
            import subprocess
            subprocess.Popen(shell_cmd, shell=True)
            logger.info(f"Ran shell command for {template_name}")
        except Exception as e:
            logger.error(f"Shell command error: {e}")
    # webhook
    send_webhook(cfg_action.get("webhook", {}), event, logger)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    region = cfg.get("region", {})
    template_folder = cfg.get("template_folder", "templates")
    scales = cfg.get("scales", [1.0])
    cv_threshold = float(cfg.get("cv_threshold", 0.87))
    cooldown = float(cfg.get("cooldown_seconds", 2.0))
    sleep_interval = float(cfg.get("sleep_interval_seconds", 0.15))
    downscale = float(cfg.get("downscale_capture", 1.0))
    preprocess_cfg = cfg.get("preprocess", {}) or {}
    phash_cfg = cfg.get("phash", {}) or {}
    ssim_cfg = cfg.get("ssim", {}) or {}
    log_cfg = cfg.get("log", {}) or {}
    action_cfg = cfg.get("action", {}) or {}

    logger = setup_logger(log_cfg.get("file", "monitor.log"),
                          int(log_cfg.get("max_bytes", 1_048_576)),
                          int(log_cfg.get("backup_count", 28)))

    # Load templates (and pre-scale)
    templates = load_templates(template_folder, scales, preprocess_cfg)
    if not templates:
        logger.error(f"No templates loaded from {template_folder}. Exiting.")
        return

    # MSS region
    cap_region = {
        "left": int(region.get("left", 0)),
        "top": int(region.get("top", 0)),
        "width": int(region.get("width", 0)),
        "height": int(region.get("height", 0)),
    }
    if cap_region["width"] <= 0 or cap_region["height"] <= 0:
        logger.error("Invalid region in config.yaml. Use roi_tool.py to select one.")
        return

    # Cooldown state
    last_trigger = defaultdict(lambda: 0.0)

    logger.info(f"Monitoring region: {cap_region}")
    logger.info(f"Templates loaded: {list(templates.keys())}")
    logger.info(f"Scales: {scales}  CV thresh: {cv_threshold}  pHash: {phash_cfg}  SSIM: {ssim_cfg}")

    with mss() as sct:
        while True:
            start = time.time()
            sct_img = sct.grab(cap_region)
            arr = np.asarray(sct_img)
            arr = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
            gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
            gray = preprocess_gray(gray, preprocess_cfg.get("blur_kernel", 0))

            if downscale != 1.0:
                new_w = max(1, int(gray.shape[1] * downscale))
                new_h = max(1, int(gray.shape[0] * downscale))
                gray_rs = cv2.resize(gray, (new_w, new_h), interpolation=cv2.INTER_AREA)
            else:
                gray_rs = gray

            for tname, variants in templates.items():
                # CV match across scales
                best_cv = -1.0
                for scale, tpl in variants:
                    # Ensure template <= image
                    if tpl.shape[0] > gray_rs.shape[0] or tpl.shape[1] > gray_rs.shape[1]:
                        continue
                    res = cv2.matchTemplate(gray_rs, tpl, cv2.TM_CCOEFF_NORMED)
                    _, max_val, _, _ = cv2.minMaxLoc(res)
                    if max_val > best_cv:
                        best_cv = max_val

                matched = False
                method = None
                score = 0.0

                if best_cv >= cv_threshold:
                    matched = True
                    method = "opencv"
                    score = float(best_cv)

                # pHash fallback
                if not matched and phash_cfg.get("enabled", True):
                    # Resize template to ROI size for fair pHash distance
                    # We'll compare pHash between capture and each template variant; use the min distance
                    distances = []
                    for _, tpl in variants:
                        tpl_rs = cv2.resize(tpl, (gray_rs.shape[1], gray_rs.shape[0]), interpolation=cv2.INTER_AREA)
                        try:
                            d = phash_distance(gray_rs, tpl_rs)
                            distances.append(d)
                        except Exception:
                            continue
                    if distances:
                        min_d = min(distances)
                        if min_d <= int(phash_cfg.get("max_distance", 8)):
                            matched = True
                            method = "phash"
                            score = float(1.0 - (min_d / 64.0))  # phash is 64-bit by default

                # Optional SSIM
                if not matched and ssim_cfg.get("enabled", False) and HAVE_SSIM:
                    ssim_scores = []
                    for _, tpl in variants:
                        s = try_ssim(gray_rs, tpl)
                        if s is not None:
                            ssim_scores.append(s)
                    if ssim_scores:
                        best_ssim = max(ssim_scores)
                        if best_ssim >= float(ssim_cfg.get("threshold", 0.92)):
                            matched = True
                            method = "ssim"
                            score = float(best_ssim)

                if matched:
                    now = time.time()
                    if now - last_trigger[tname] >= cooldown:
                        last_trigger[tname] = now
                        logger.info(f"TRIGGER: {tname} via {method} score={score:.3f}")
                        run_action(action_cfg, logger, tname, score, method)

            # pacing
            elapsed = time.time() - start
            time.sleep(max(0.0, sleep_interval - elapsed))

if __name__ == "__main__":
    main()
