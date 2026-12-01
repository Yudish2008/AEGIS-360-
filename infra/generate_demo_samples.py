"""Generate clearly labeled synthetic UAV test imagery, video, and telemetry for demos."""

import json
import math
from pathlib import Path

import cv2
import numpy as np


def generate_samples(out_dir: Path) -> None:
    """Write synthetic flood PNG, synthetic MP4 clip, metadata JSON, and ground-truth JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)

    width, height = 640, 480
    # Synthetic terrain (green/brown) + synthetic standing water zone (blue/cyan)
    img = np.full((height, width, 3), (45, 90, 60), dtype=np.uint8)
    img[200:440, 120:520] = (180, 130, 30)
    cv2.putText(
        img,
        "SYNTHETIC DEMO FRAME - NOT REAL IMAGERY",
        (16, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    png_path = out_dir / "synthetic_uav_flood_frame.png"
    cv2.imwrite(str(png_path), img)

    # Synthetic 8-frame UAV pass MP4 clip
    mp4_path = out_dir / "synthetic_uav_flood_clip.mp4"
    writer = cv2.VideoWriter(
        str(mp4_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        4.0,
        (width, height),
    )
    if not writer.isOpened():
        raise RuntimeError("Could not initialize OpenCV mp4v VideoWriter.")
    try:
        for i in range(8):
            frame = img.copy()
            cv2.putText(
                frame,
                f"Frame {i} (Synthetic)",
                (16, 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (230, 240, 250),
                2,
                cv2.LINE_AA,
            )
            writer.write(frame)
    finally:
        writer.release()

    lat0, lon0, alt_m, focal_px = 12.9716, 77.5946, 80.0, 800.0
    metadata = {
        "note": "SYNTHETIC DEMO TELEMETRY - NOT REAL FLIGHT DATA",
        "source_type": "uav",
        "captured_at_utc": "2026-12-01T05:30:00Z",
        "gnss": {
            "lat": lat0,
            "lon": lon0,
            "altitude_m": alt_m,
            "horizontal_accuracy_m": 1.5,
        },
        "orientation": {"yaw_deg": 0.0, "pitch_deg": -90.0, "roll_deg": 0.0},
        "intrinsics": {"focal_length_px": focal_px},
    }
    (out_dir / "synthetic_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    # Flood box spans x=[120..520], y=[200..440] -> center (320, 320), dy=+80px south => -8m North
    d_north_m = -((320.0 - 240.0) / focal_px) * alt_m
    expected_lat = round(lat0 + math.degrees(d_north_m / 6_378_137.0), 7)
    ground_truth = {
        "note": "SYNTHETIC GROUND TRUTH CHECKPOINT FOR DEMO ACCURACY CHECK",
        "points": [
            {
                "label": "flooded_area",
                "true_lat": expected_lat,
                "true_lon": lon0,
            }
        ],
    }
    (out_dir / "synthetic_ground_truth.json").write_text(
        json.dumps(ground_truth, indent=2), encoding="utf-8"
    )
    print(f"Generated synthetic demo files in {out_dir}")


if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parents[1]
    generate_samples(repo_root / "docs" / "demo_samples")
