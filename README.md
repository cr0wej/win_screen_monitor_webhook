# Windows Screen Monitor (ROI + Templates + pHash + Webhook + Service)

A Windows-focused tool that monitors a specific screen region and triggers actions when that region matches any of your predefined template images.

## Features
- ROI selector GUI (`roi_tool.py`) to pick a region and capture templates.
- Multi-template **OpenCV** matching with **multi-scale** support.
- **pHash** fallback (Pillow + imagehash) for robust matching under small visual changes.
- Optional **SSIM** (if you install `scikit-image`).
- Debounce/cooldown per-template.
- Webhook action with **HMAC** signing + retries, plus optional shell command.
- Logging with `RotatingFileHandler` (configurable).
- Windows **Service** wrapper (`service_windows.py`) via `pywin32`.

## Quick Start
1. Install Python 3.10+ on Windows.
2. Create and activate a virtual environment.
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   # (Optional) for SSIM:
   pip install scikit-image
   ```
4. Select a region & capture templates:
   ```bash
   python roi_tool.py
   # Drag to select, press 's' to save a template image into ./templates
   # Repeat to capture all needed templates. Then copy the ROI coords to config.yaml.
   ```
5. Edit `config.yaml`:
   - Set `region.left/top/width/height` from the ROI tool output.
   - Put your PNGs/JPGs into the `templates` folder.
   - Adjust thresholds and actions (shell command or webhook).

6. Run the monitor:
   ```bash
   python monitor.py --config config.yaml
   ```

## Actions
- **Shell command**: Set `action.shell_command` in `config.yaml`.
- **Webhook**: Enable and configure `action.webhook.*`. HMAC signing provided.

Example webhook event JSON:
```json
{
  "event": {
    "template": "ok_button.png",
    "score": 0.94,
    "method": "opencv",
    "timestamp": 1737240000
  },
  "your_extra_fields": "value"
}
```

## Windows Service (optional)
1. Install pywin32 post-install (sometimes needed):
   ```bash
   python -m pip install pywin32
   python -m pywin32_postinstall -install
   ```
2. Install the service (elevated PowerShell/CMD):
   ```powershell
   cd <project-folder>
   python service_windows.py install --config "C:\full\path\to\config.yaml"
   python service_windows.py start
   # Later:
   python service_windows.py stop
   python service_windows.py remove
   ```

## Tuning
- Increase `scales` with values around display scaling (e.g., 0.9, 1.0, 1.1, 1.25).
- Raise `cv_threshold` to reduce false positives; lower it to catch more matches.
- `phash.max_distance`: smaller = stricter. 6–10 often works well.
- Add Gaussian blur (`preprocess.blur_kernel: 3`) for noisy UIs.
- Set `sleep_interval_seconds` for responsiveness vs CPU usage.

## Notes
- For **multiple monitors**, the ROI selector captures from your primary monitor.
- If the target moves, widen your ROI or use a smaller template of the unique visual feature.
- If performance is an issue, reduce the number of templates and scales, or increase `sleep_interval_seconds`.

## License
MIT
