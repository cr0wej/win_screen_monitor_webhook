\
"""
ROI selector & template capturer for Windows.

- Drag to select a screen region.
- Press 'S' to save a template image (PNG) of the selected region.
- Press 'N' to capture a new template name.
- Press 'Q' or ESC to quit.

Dependencies: mss, opencv-python
"""

import os
import cv2
import numpy as np
from mss import mss

TEMPLATES_DIR = "templates"
os.makedirs(TEMPLATES_DIR, exist_ok=True)

def select_region_interactive():
    with mss() as sct:
        monitor = sct.monitors[1]  # primary monitor
        img = np.array(sct.grab(monitor))
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    clone = img.copy()
    roi = [0, 0, 0, 0]
    selecting = False
    start_pt = (0, 0)

    def mouse_cb(event, x, y, flags, param):
        nonlocal selecting, start_pt, img, roi
        if event == cv2.EVENT_LBUTTONDOWN:
            selecting = True
            start_pt = (x, y)
        elif event == cv2.EVENT_MOUSEMOVE and selecting:
            img = clone.copy()
            cv2.rectangle(img, start_pt, (x, y), (0, 255, 0), 2)
        elif event == cv2.EVENT_LBUTTONUP:
            selecting = False
            img = clone.copy()
            cv2.rectangle(img, start_pt, (x, y), (0, 255, 0), 2)
            x1, y1 = start_pt
            x2, y2 = x, y
            left, top = min(x1, x2), min(y1, y2)
            width, height = abs(x2 - x1), abs(y2 - y1)
            roi = [left, top, width, height]

    cv2.namedWindow("Select ROI - drag mouse, press 'Q' to quit")
    cv2.setMouseCallback("Select ROI - drag mouse, press 'Q' to quit", mouse_cb)

    while True:
        cv2.imshow("Select ROI - drag mouse, press 'Q' to quit", img)
        key = cv2.waitKey(1) & 0xFF
        if key in (27, ord('q')):
            break
        if key == ord('s'):
            if roi[2] > 1 and roi[3] > 1:
                with mss() as sct:
                    region = {"left": roi[0], "top": roi[1], "width": roi[2], "height": roi[3]}
                    cap = sct.grab(region)
                    frame = np.array(cap)
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                # ask for a file name
                name = input("Template filename (without extension): ").strip() or "template"
                out_path = os.path.join(TEMPLATES_DIR, f"{name}.png")
                cv2.imwrite(out_path, frame)
                print(f"Saved {out_path}")
            else:
                print("Select a valid ROI first (drag with the mouse).")

    cv2.destroyAllWindows()
    return {"left": roi[0], "top": roi[1], "width": roi[2], "height": roi[3]}

if __name__ == "__main__":
    cfg_region = select_region_interactive()
    print("Selected region:", cfg_region)
    print("Reminder: update your config.yaml with these values under 'region'.")
