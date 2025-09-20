#!/usr/bin/env python3
"""
Enhanced ROI selector & configuration tool for Windows Screen Monitor.

Features:
- Visual ROI selection and template capture
- Webhook configuration GUI
- Template management
- Live config editing and validation
"""

import os
import cv2
import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import yaml
from mss import mss
import threading
import requests
from utils import hmac_sign
import json
import time

TEMPLATES_DIR = "templates"
CONFIG_FILE = "config.yaml"

class ScreenMonitorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Windows Screen Monitor Configuration")
        self.root.geometry("800x600")
        
        # Load existing config or create default
        self.config = self.load_config()
        
        self.create_widgets()
        self.populate_from_config()
        
    def load_config(self):
        """Load existing config or create default"""
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r') as f:
                return yaml.safe_load(f)
        else:
            return self.default_config()
    
    def default_config(self):
        """Default configuration structure"""
        return {
            'region': {'left': 100, 'top': 100, 'width': 300, 'height': 200},
            'template_folder': 'templates',
            'scales': [0.75, 1.0, 1.25],
            'cv_threshold': 0.87,
            'phash': {'enabled': True, 'max_distance': 8},
            'ssim': {'enabled': False, 'threshold': 0.92},
            'cooldown_seconds': 2.0,
            'sleep_interval_seconds': 0.15,
            'downscale_capture': 1.0,
            'log': {
                'file': 'monitor.log',
                'max_bytes': 1048576,
                'backup_count': 28
            },
            'action': {
                'shell_command': '',
                'webhook': {
                    'enabled': False,
                    'url': '',
                    'method': 'POST',
                    'hmac_secret': '',
                    'hmac_header': 'X-Signature',
                    'timestamp_header': 'X-Timestamp',
                    'timeout_seconds': 6,
                    'retries': 3,
                    'backoff_seconds': 2,
                    'verify_tls': True,
                    'extra_json': {}
                }
            },
            'preprocess': {'blur_kernel': 0}
        }
    
    def create_widgets(self):
        """Create the main GUI interface"""
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # ROI & Templates Tab
        self.create_roi_tab(notebook)
        
        # Webhook Configuration Tab
        self.create_webhook_tab(notebook)
        
        # General Settings Tab
        self.create_settings_tab(notebook)
        
        # Save/Load buttons
        button_frame = ttk.Frame(self.root)
        button_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(button_frame, text="Save Configuration", 
                  command=self.save_config).pack(side=tk.RIGHT, padx=5)
        ttk.Button(button_frame, text="Test Webhook", 
                  command=self.test_webhook).pack(side=tk.RIGHT, padx=5)
        ttk.Button(button_frame, text="Select ROI", 
                  command=self.select_roi_interactive).pack(side=tk.LEFT, padx=5)
    
    def create_roi_tab(self, notebook):
        """Create ROI and template management tab"""
        roi_frame = ttk.Frame(notebook)
        notebook.add(roi_frame, text="ROI & Templates")
        
        # ROI Settings
        roi_group = ttk.LabelFrame(roi_frame, text="Screen Region")
        roi_group.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(roi_group, text="Left:").grid(row=0, column=0, padx=5, pady=2)
        self.roi_left = tk.IntVar()
        ttk.Entry(roi_group, textvariable=self.roi_left, width=10).grid(row=0, column=1, padx=5, pady=2)
        
        ttk.Label(roi_group, text="Top:").grid(row=0, column=2, padx=5, pady=2)
        self.roi_top = tk.IntVar()
        ttk.Entry(roi_group, textvariable=self.roi_top, width=10).grid(row=0, column=3, padx=5, pady=2)
        
        ttk.Label(roi_group, text="Width:").grid(row=1, column=0, padx=5, pady=2)
        self.roi_width = tk.IntVar()
        ttk.Entry(roi_group, textvariable=self.roi_width, width=10).grid(row=1, column=1, padx=5, pady=2)
        
        ttk.Label(roi_group, text="Height:").grid(row=1, column=2, padx=5, pady=2)
        self.roi_height = tk.IntVar()
        ttk.Entry(roi_group, textvariable=self.roi_height, width=10).grid(row=1, column=3, padx=5, pady=2)
        
        # Template Management
        template_group = ttk.LabelFrame(roi_frame, text="Templates")
        template_group.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # Template list
        template_list_frame = ttk.Frame(template_group)
        template_list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.template_listbox = tk.Listbox(template_list_frame)
        self.template_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        template_scroll = ttk.Scrollbar(template_list_frame, orient=tk.VERTICAL, command=self.template_listbox.yview)
        template_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.template_listbox.config(yscrollcommand=template_scroll.set)
        
        # Template buttons
        template_btn_frame = ttk.Frame(template_group)
        template_btn_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(template_btn_frame, text="Refresh List", command=self.refresh_templates).pack(side=tk.LEFT, padx=2)
        ttk.Button(template_btn_frame, text="Delete Selected", command=self.delete_template).pack(side=tk.LEFT, padx=2)
        
        self.refresh_templates()
    
    def create_webhook_tab(self, notebook):
        """Create webhook configuration tab"""
        webhook_frame = ttk.Frame(notebook)
        notebook.add(webhook_frame, text="Webhook Configuration")
        
        # Enable webhook
        self.webhook_enabled = tk.BooleanVar()
        ttk.Checkbutton(webhook_frame, text="Enable Webhook", 
                       variable=self.webhook_enabled).pack(anchor=tk.W, padx=10, pady=5)
        
        # Basic webhook settings
        basic_group = ttk.LabelFrame(webhook_frame, text="Basic Settings")
        basic_group.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(basic_group, text="Webhook URL:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.webhook_url = tk.StringVar()
        ttk.Entry(basic_group, textvariable=self.webhook_url, width=60).grid(row=0, column=1, columnspan=2, padx=5, pady=2)
        
        ttk.Label(basic_group, text="HTTP Method:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        self.webhook_method = tk.StringVar()
        method_combo = ttk.Combobox(basic_group, textvariable=self.webhook_method, 
                                   values=['POST', 'PUT', 'PATCH'], width=10, state='readonly')
        method_combo.grid(row=1, column=1, sticky=tk.W, padx=5, pady=2)
        
        ttk.Label(basic_group, text="Timeout (seconds):").grid(row=1, column=2, sticky=tk.W, padx=5, pady=2)
        self.webhook_timeout = tk.IntVar()
        ttk.Entry(basic_group, textvariable=self.webhook_timeout, width=10).grid(row=1, column=3, padx=5, pady=2)
        
        # Security settings
        security_group = ttk.LabelFrame(webhook_frame, text="Security Settings")
        security_group.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(security_group, text="HMAC Secret:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.webhook_secret = tk.StringVar()
        ttk.Entry(security_group, textvariable=self.webhook_secret, width=40, show="*").grid(row=0, column=1, padx=5, pady=2)
        
        ttk.Label(security_group, text="Signature Header:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        self.webhook_sig_header = tk.StringVar()
        ttk.Entry(security_group, textvariable=self.webhook_sig_header, width=20).grid(row=1, column=1, padx=5, pady=2)
        
        self.webhook_verify_tls = tk.BooleanVar()
        ttk.Checkbutton(security_group, text="Verify TLS Certificate", 
                       variable=self.webhook_verify_tls).grid(row=2, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        # Retry settings
        retry_group = ttk.LabelFrame(webhook_frame, text="Retry Settings")
        retry_group.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(retry_group, text="Max Retries:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.webhook_retries = tk.IntVar()
        ttk.Entry(retry_group, textvariable=self.webhook_retries, width=10).grid(row=0, column=1, padx=5, pady=2)
        
        ttk.Label(retry_group, text="Backoff Seconds:").grid(row=0, column=2, sticky=tk.W, padx=5, pady=2)
        self.webhook_backoff = tk.DoubleVar()
        ttk.Entry(retry_group, textvariable=self.webhook_backoff, width=10).grid(row=0, column=3, padx=5, pady=2)
        
        # Extra JSON
        extra_group = ttk.LabelFrame(webhook_frame, text="Extra JSON Data")
        extra_group.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        self.extra_json_text = tk.Text(extra_group, height=6, width=70)
        self.extra_json_text.pack(padx=5, pady=5)
        
        ttk.Label(extra_group, text="Additional JSON fields to include in webhook payload (valid JSON object)").pack(padx=5)
    
    def create_settings_tab(self, notebook):
        """Create general settings tab"""
        settings_frame = ttk.Frame(notebook)
        notebook.add(settings_frame, text="Detection Settings")
        
        # Detection settings
        detection_group = ttk.LabelFrame(settings_frame, text="Template Matching")
        detection_group.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Label(detection_group, text="OpenCV Threshold:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.cv_threshold = tk.DoubleVar()
        ttk.Entry(detection_group, textvariable=self.cv_threshold, width=10).grid(row=0, column=1, padx=5, pady=2)
        
        ttk.Label(detection_group, text="Cooldown Seconds:").grid(row=0, column=2, sticky=tk.W, padx=5, pady=2)
        self.cooldown_seconds = tk.DoubleVar()
        ttk.Entry(detection_group, textvariable=self.cooldown_seconds, width=10).grid(row=0, column=3, padx=5, pady=2)
        
        # pHash settings
        phash_group = ttk.LabelFrame(settings_frame, text="pHash Fallback")
        phash_group.pack(fill=tk.X, padx=10, pady=5)
        
        self.phash_enabled = tk.BooleanVar()
        ttk.Checkbutton(phash_group, text="Enable pHash fallback", 
                       variable=self.phash_enabled).grid(row=0, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        ttk.Label(phash_group, text="Max Distance:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        self.phash_distance = tk.IntVar()
        ttk.Entry(phash_group, textvariable=self.phash_distance, width=10).grid(row=1, column=1, padx=5, pady=2)
    
    def populate_from_config(self):
        """Load values from config into GUI elements"""
        # ROI
        region = self.config.get('region', {})
        self.roi_left.set(region.get('left', 0))
        self.roi_top.set(region.get('top', 0))
        self.roi_width.set(region.get('width', 300))
        self.roi_height.set(region.get('height', 200))
        
        # Webhook settings
        webhook = self.config.get('action', {}).get('webhook', {})
        self.webhook_enabled.set(webhook.get('enabled', False))
        self.webhook_url.set(webhook.get('url', ''))
        self.webhook_method.set(webhook.get('method', 'POST'))
        self.webhook_timeout.set(webhook.get('timeout_seconds', 6))
        self.webhook_secret.set(webhook.get('hmac_secret', ''))
        self.webhook_sig_header.set(webhook.get('hmac_header', 'X-Signature'))
        self.webhook_verify_tls.set(webhook.get('verify_tls', True))
        self.webhook_retries.set(webhook.get('retries', 3))
        self.webhook_backoff.set(webhook.get('backoff_seconds', 2.0))
        
        extra_json = webhook.get('extra_json', {})
        self.extra_json_text.delete(1.0, tk.END)
        if extra_json:
            self.extra_json_text.insert(1.0, json.dumps(extra_json, indent=2))
        
        # Detection settings
        self.cv_threshold.set(self.config.get('cv_threshold', 0.87))
        self.cooldown_seconds.set(self.config.get('cooldown_seconds', 2.0))
        
        phash = self.config.get('phash', {})
        self.phash_enabled.set(phash.get('enabled', True))
        self.phash_distance.set(phash.get('max_distance', 8))
    
    def save_config(self):
        """Save current GUI values to config file"""
        try:
            # Update config with GUI values
            self.config['region'] = {
                'left': self.roi_left.get(),
                'top': self.roi_top.get(),
                'width': self.roi_width.get(),
                'height': self.roi_height.get()
            }
            
            # Parse extra JSON
            extra_json = {}
            extra_text = self.extra_json_text.get(1.0, tk.END).strip()
            if extra_text:
                extra_json = json.loads(extra_text)
            
            self.config['action']['webhook'] = {
                'enabled': self.webhook_enabled.get(),
                'url': self.webhook_url.get(),
                'method': self.webhook_method.get(),
                'hmac_secret': self.webhook_secret.get(),
                'hmac_header': self.webhook_sig_header.get(),
                'timestamp_header': self.config['action']['webhook'].get('timestamp_header', 'X-Timestamp'),
                'timeout_seconds': self.webhook_timeout.get(),
                'retries': self.webhook_retries.get(),
                'backoff_seconds': self.webhook_backoff.get(),
                'verify_tls': self.webhook_verify_tls.get(),
                'extra_json': extra_json
            }
            
            self.config['cv_threshold'] = self.cv_threshold.get()
            self.config['cooldown_seconds'] = self.cooldown_seconds.get()
            self.config['phash'] = {
                'enabled': self.phash_enabled.get(),
                'max_distance': self.phash_distance.get()
            }
            
            # Save to file
            with open(CONFIG_FILE, 'w') as f:
                yaml.dump(self.config, f, default_flow_style=False, indent=2)
            
            messagebox.showinfo("Success", f"Configuration saved to {CONFIG_FILE}")
            
        except json.JSONDecodeError as e:
            messagebox.showerror("JSON Error", f"Invalid JSON in Extra Data field:\n{str(e)}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save configuration:\n{str(e)}")
    
    def test_webhook(self):
        """Test the webhook configuration"""
        if not self.webhook_enabled.get():
            messagebox.showwarning("Warning", "Webhook is not enabled")
            return
            
        url = self.webhook_url.get().strip()
        if not url:
            messagebox.showwarning("Warning", "Please enter a webhook URL")
            return
        
        # Create test payload
        test_event = {
            "template": "test_template.png",
            "score": 0.95,
            "method": "test",
            "timestamp": int(time.time())
        }
        
        extra_json = {}
        extra_text = self.extra_json_text.get(1.0, tk.END).strip()
        if extra_text:
            try:
                extra_json = json.loads(extra_text)
            except json.JSONDecodeError as e:
                messagebox.showerror("JSON Error", f"Invalid JSON in Extra Data field:\n{str(e)}")
                return
        
        payload = {"event": test_event, **extra_json}
        headers = {"Content-Type": "application/json"}
        
        # Add HMAC if configured
        secret = self.webhook_secret.get().strip()
        if secret:
            timestamp = str(int(time.time()))
            signature = hmac_sign(secret, payload, timestamp)
            headers[self.webhook_sig_header.get()] = signature
            headers[self.config['action']['webhook'].get('timestamp_header', 'X-Timestamp')] = timestamp
        
        # Send test webhook
        def send_test():
            try:
                response = requests.request(
                    method=self.webhook_method.get(),
                    url=url,
                    json=payload,
                    headers=headers,
                    timeout=self.webhook_timeout.get(),
                    verify=self.webhook_verify_tls.get()
                )
                
                if 200 <= response.status_code < 300:
                    messagebox.showinfo("Success", f"Test webhook sent successfully!\nStatus: {response.status_code}")
                else:
                    messagebox.showwarning("Warning", f"Webhook returned status {response.status_code}:\n{response.text[:200]}")
                    
            except Exception as e:
                messagebox.showerror("Error", f"Failed to send test webhook:\n{str(e)}")
        
        # Send in background thread to avoid blocking GUI
        threading.Thread(target=send_test, daemon=True).start()
    
    def select_roi_interactive(self):
        """Launch interactive ROI selection"""
        def roi_thread():
            roi = select_region_interactive()
            # Update GUI with selected region
            self.root.after(0, lambda: self.update_roi_from_selection(roi))
        
        threading.Thread(target=roi_thread, daemon=True).start()
    
    def update_roi_from_selection(self, roi):
        """Update ROI fields from interactive selection"""
        if roi and roi.get('width', 0) > 0 and roi.get('height', 0) > 0:
            self.roi_left.set(roi['left'])
            self.roi_top.set(roi['top'])
            self.roi_width.set(roi['width'])
            self.roi_height.set(roi['height'])
            messagebox.showinfo("ROI Selected", "Screen region updated! Don't forget to save configuration.")
    
    def refresh_templates(self):
        """Refresh the template list"""
        self.template_listbox.delete(0, tk.END)
        if os.path.exists(TEMPLATES_DIR):
            for filename in sorted(os.listdir(TEMPLATES_DIR)):
                if filename.lower().endswith(('.png', '.jpg', '.jpeg')):
                    self.template_listbox.insert(tk.END, filename)
    
    def delete_template(self):
        """Delete selected template"""
        selection = self.template_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a template to delete")
            return
            
        filename = self.template_listbox.get(selection[0])
        if messagebox.askyesno("Confirm Delete", f"Delete template '{filename}'?"):
            try:
                os.remove(os.path.join(TEMPLATES_DIR, filename))
                self.refresh_templates()
                messagebox.showinfo("Success", f"Template '{filename}' deleted")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete template:\n{str(e)}")

def select_region_interactive():
    """Interactive ROI selection (same as original roi_tool.py but returns region)"""
    os.makedirs(TEMPLATES_DIR, exist_ok=True)
    
    with mss() as sct:
        monitor = sct.monitors[1]  # primary monitor
        img = np.array(sct.grab(monitor))
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    clone = img.copy()
    roi = [0, 0, 0, 0]
    selecting = False
    start_pt = (0, 0)
    templates_captured = 0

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

    cv2.namedWindow("Select ROI - drag mouse, 'S' to save template, 'Q' to quit")
    cv2.setMouseCallback("Select ROI - drag mouse, 'S' to save template, 'Q' to quit", mouse_cb)

    while True:
        cv2.imshow("Select ROI - drag mouse, 'S' to save template, 'Q' to quit", img)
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
                
                templates_captured += 1
                name = f"template_{templates_captured:03d}"
                out_path = os.path.join(TEMPLATES_DIR, f"{name}.png")
                cv2.imwrite(out_path, frame)
                print(f"Saved {out_path}")
            else:
                print("Select a valid ROI first (drag with the mouse).")

    cv2.destroyAllWindows()
    return {"left": roi[0], "top": roi[1], "width": roi[2], "height": roi[3]}

def main():
    root = tk.Tk()
    app = ScreenMonitorGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()