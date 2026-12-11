"""
Camera Widget Implementation for CYRA.

This module implements the camera widget described in the CYRA spec,
providing camera control capabilities including live video capture and display.
"""

import sys
from pathlib import Path

# Try to import common camera-related modules
try:
    import pygetwindow as gw
    HAS_PYGETWINDOW = True
except ImportError:
    HAS_PYGETWINDOW = False

try:
    import cv2
    HAS_OPENCV = True
except ImportError:
    HAS_OPENCV = False


class CameraWidget:
    """Camera widget controller for CYRA."""

    def __init__(self, app_name: str = "CYRA-Camera"):
        self.app_name = app_name
        self.is_initialized = False
        self.cap = None
        self.frame_count = 0
        self.running = False

    def initialize(self) -> bool:
        """Initialize the camera device."""
        if not HAS_OPENCV:
            print("[CameraWidget] ERROR: OpenCV not available. Cannot open camera.")
            return False

        cap = cv2.VideoCapture(0)
        if not cap or not cap.isOpened():
            if cap is not None:
                cap.release()
            print("[CameraWidget] ERROR: No cameras detected on the system.")
            return False

        self.cap = cap
        self.is_initialized = True
        print("[CameraWidget] Initialized default camera (index 0)")
        return True

    def capture_frame(self) -> bytes:
        """Capture a single frame from the camera."""
        if not self.cap or not self.cap.isOpened():
            return b""
        ret, frame = self.cap.read()
        if ret and frame is not None:
            self.frame_count += 1
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            ok, jpeg_bytes = cv2.imencode(".jpg", frame_rgb)
            return jpeg_bytes.tobytes() if ok else b""
        return b""

    def display_frame(self, surface=None):
        """Display a frame on a matplotlib figure."""
        if not self.cap or not self.cap.isOpened():
            return
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            return
        ret, frame = self.cap.read()
        if ret and frame is not None:
            self.frame_count += 1
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = cv2.resize(frame_rgb, (640, 480))
            _fig, ax = plt.subplots(figsize=(8, 6))
            ax.imshow(img, cmap="gray")
            ax.set_title(f"CYRA Camera - Frame {self.frame_count}")
            plt.draw()
            plt.pause(0.01)

    def toggle(self):
        """Toggle camera on/off."""
        if self.is_initialized and self.cap:
            if self.cap.isOpened():
                self.cap.release()
                self.cap = None
                self.is_initialized = False
                print("[CameraWidget] Camera turned OFF")
            else:
                self.initialize()
                print("[CameraWidget] Camera turned ON")
        else:
            self.initialize()

    def get_status(self) -> dict:
        """Return camera status information."""
        return {
            "initialized": self.is_initialized,
            "cap_open": self.cap is not None,
            "frame_count": self.frame_count,
        }


def create_camera_widget(app_name: str = "CYRA-Camera") -> CameraWidget:
    """Factory function to create a camera widget instance."""
    widget = CameraWidget(app_name=app_name)
    if widget.initialize():
        return widget
    else:
        raise RuntimeError("Failed to initialize camera widget")


# Example usage when imported
if __name__ == "__main__":
    # Quick test if run directly
    widget = create_camera_widget()
    if widget.is_initialized:
        widget.toggle()
        print("Camera widget ready!")
    else:
        print("Camera widget could not be initialized.")
