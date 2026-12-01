# AEGIS 360 Hackathon Demo Guide

> **Honesty Reminder:** The sample generator produces **synthetic demonstration assets** for repeatable live walkthroughs. Always distinguish real model/rule outputs from synthetic demo inputs and never claim field accuracy unless measured against real ground-truth data.

## 1. Generate Synthetic Demo Files (Optional)

From `aegis-360/`:

```powershell
.\.venv\Scripts\python.exe infra/generate_demo_samples.py
```

This creates labeled synthetic files in `docs/demo_samples/`:
- `synthetic_uav_flood_frame.png` (and `synthetic_uav_flood_clip.mp4`)
- `synthetic_metadata.json` (`lat=12.9716`, `lon=77.5946`, `altitude_m=80`, `pitch=-90`, `yaw=0`, `focal_length_px=800`)
- `synthetic_ground_truth.json` (checkpoint matching the synthetic flood box center)

## 2. Live 5-Minute Walkthrough (Judges' Criteria Map)

1. **Open Viewing & Security Controls (Stage 2):**
   - Open `http://127.0.0.1:5173` — **Public Viewer Mode** lets reviewers inspect missions, maps, and plans immediately without signing in.
   - Click **Operator / Reviewer Sign-In** and sign in as `operator` (`operator-demo-2026`) or `admin` (`admin-demo-2026`) to unlock mission creation and uploads.
   - Create a mission (e.g., *River Basin Flood Survey*) and upload `synthetic_uav_flood_frame.png` with the GNSS/camera fields from `synthetic_metadata.json` (plus an optional second upload with empty GNSS to show `missing_fields` flagging without inventing values).
2. **Vision Analysis & Limits (Stage 3):**
   - Click **Run Analysis**.
   - Show the **Model & Rule Limits** notice (`opencv-hog-pedestrian+rule-flood` or `gemini-3.5-flash-lite+opencv-hog+rule-flood` when `GEMINI_API_KEY` is set), the annotated preview frame, and the `.png`/`.mp4` download.
3. **Geospatial Assessment & <= 10 m Check (Stage 4):**
   - Switch to **Post-Mission Map**.
   - Toggle between **Satellite Map**, **Street Map**, and **Offline Grid**, inspect markers + dashed uncertainty circles, export **GeoJSON**/**CSV**, and submit the coordinates from `synthetic_ground_truth.json` to measure `mean_error_m` against the `<= 10 m` target.
4. **Traceable Advisory Support & Human Review (Stage 5):**
   - Switch to **Response Support**.
   - Click **Load Synthetic Demo Context** (explicitly labeled synthetic GIS data), then **Generate Advisory Response Plans**.
   - Walk through the 4-step workflow trace and 3 competing hypothetical plans with non-certification disclaimers.
   - Sign out, sign in as `reviewer` (`reviewer-demo-2026`), submit a **Human Review Decision**, and inspect the **Audit Log** tab (accessibility check: navigate controls via `Tab` / `Enter`).
