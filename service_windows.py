\
"""
Windows Service wrapper for the screen monitor using pywin32.

Usage (from elevated PowerShell):
    python service_windows.py install --config "C:\\path\\to\\config.yaml"
    python service_windows.py start
    python service_windows.py stop
    python service_windows.py remove
"""

import win32serviceutil
import win32service
import win32event
import servicemanager
import socket
import sys
import os
import subprocess
import time

# Adjust these names to be unique on your system
SVC_NAME = "WinScreenMonitorSvc"
SVC_DISPLAY_NAME = "Windows Screen Monitor Service"
SVC_DESCRIPTION = "Monitors a screen region for template matches and triggers actions."

class ScreenMonitorService(win32serviceutil.ServiceFramework):
    _svc_name_ = SVC_NAME
    _svc_display_name_ = SVC_DISPLAY_NAME
    _svc_description_ = SVC_DESCRIPTION

    def __init__(self, args):
        win32serviceutil.ServiceFramework.__init__(self, args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        socket.setdefaulttimeout(60)
        self.proc = None

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            # Give it a moment
            for _ in range(20):
                if self.proc.poll() is not None:
                    break
                time.sleep(0.2)
            if self.proc.poll() is None:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        win32event.SetEvent(self.hWaitStop)

    def SvcDoRun(self):
        servicemanager.LogMsg(servicemanager.EVENTLOG_INFORMATION_TYPE,
                              servicemanager.PYS_SERVICE_STARTED,
                              (self._svc_name_, ""))
        self.main()

    def main(self):
        # Find config arg passed during install
        # win32serviceutil stores options after 'start' as command line arguments
        # We'll scan sys.argv for --config or default to config.yaml in the same directory
        args = sys.argv[1:]
        config_path = None
        for i, a in enumerate(args):
            if a == "--config" and i + 1 < len(args):
                config_path = args[i + 1]
                break
        if not config_path:
            # fallback: try alongside this script
            config_path = os.path.join(os.path.dirname(sys.executable), "config.yaml")
            if not os.path.exists(config_path):
                config_path = os.path.join(os.path.dirname(__file__), "config.yaml")

        # Launch monitor.py in a subprocess
        script_dir = os.path.dirname(os.path.abspath(__file__))
        monitor_script = os.path.join(script_dir, "monitor.py")
        python_exe = sys.executable  # service's Python interpreter
        cmd = [python_exe, monitor_script, "--config", config_path]

        # Use creationflags to detach window
        CREATE_NO_WINDOW = 0x08000000
        self.proc = subprocess.Popen(cmd, creationflags=CREATE_NO_WINDOW, cwd=script_dir)

        # Wait until stop signal
        win32event.WaitForSingleObject(self.hWaitStop, win32event.INFINITE)

if __name__ == '__main__':
    if "install" in sys.argv:
        # Allow passing --config C:\path\to\config.yaml after 'install'
        pass
    win32serviceutil.HandleCommandLine(ScreenMonitorService)
