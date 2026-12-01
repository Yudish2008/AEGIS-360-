"""Media decoding, EXIF extraction, model/rule-based detection, and annotated output rendering."""

from __future__ import annotations

import base64
import math
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from PIL import ExifTags, Image
from pydantic import BaseModel, Field

from services.api.app.schemas import (
    BoundingBoxPx,
    DamageObservation,
    DetectionRecord,
    MediaKind,
)


@dataclass(frozen=True)
class SampledFrame:
    """Single decoded BGR image frame with its index and timestamp."""

    frame_index: int
    timestamp_sec: float
    bgr: np.ndarray


@dataclass(frozen=True)
class MediaAnalysisResult:
    """Complete output of Stage 3 media analysis and annotation."""

    detector_backend: str
    supported_classes: list[str]
    unsupported_classes: list[str]
    model_limits: list[str]
    frames_processed: int
    total_frames_sampled: int
    frame_width_px: int
    frame_height_px: int
    annotated_media_kind: MediaKind
    annotated_content_type: str
    annotated_rel_path: str
    preview_rel_path: str
    exif_summary: dict[str, str | float | None]
    detections: list[DetectionRecord]
    damage_observations: list[DamageObservation]


class _GeminiDetectionItem(BaseModel):
    label: Literal["person", "vehicle", "building", "damage_indicator", "other"]
    raw_label: str
    confidence: float = Field(ge=0.0, le=1.0)
    ymin: float = Field(ge=0.0, le=1000.0)
    xmin: float = Field(ge=0.0, le=1000.0)
    ymax: float = Field(ge=0.0, le=1000.0)
    xmax: float = Field(ge=0.0, le=1000.0)
    notes: str


class _GeminiDamageItem(BaseModel):
    category: Literal["flood_water_extent", "structural_damage", "road_obstruction", "other"]
    severity: Literal["low", "moderate", "severe", "unknown"]
    description: str


class _GeminiFrameResponse(BaseModel):
    detections: list[_GeminiDetectionItem] = Field(default_factory=list)
    damage_observations: list[_GeminiDamageItem] = Field(default_factory=list)


_COLOR_MAP: dict[str, tuple[int, int, int]] = {
    "person": (80, 220, 100),
    "vehicle": (56, 189, 248),
    "building": (251, 191, 36),
    "flooded_area": (240, 160, 40),
    "damage_indicator": (100, 100, 250),
    "other": (200, 200, 200),
}


def _rational_to_float(value: object) -> float | None:
    try:
        return float(value)  # handles PIL IFDRational and numeric scalars
    except (TypeError, ValueError, ZeroDivisionError):
        if isinstance(value, tuple) and len(value) == 2 and value[1]:
            return float(value[0]) / float(value[1])
        return None


def _dms_to_decimal(dms: object, ref: object) -> float | None:
    if not isinstance(dms, (list, tuple)) or len(dms) != 3:
        return None
    parts = [_rational_to_float(item) for item in dms]
    if any(p is None for p in parts):
        return None
    deg, mins, secs = parts[0], parts[1], parts[2]
    assert deg is not None and mins is not None and secs is not None
    decimal = deg + (mins / 60.0) + (secs / 3600.0)
    if isinstance(ref, str) and ref.upper() in ("S", "W"):
        decimal = -decimal
    return round(decimal, 7)


def extract_exif_summary(file_path: Path, media_kind: MediaKind) -> dict[str, str | float | None]:
    """Read real EXIF fields from images when present; never invent absent metadata."""
    if media_kind != "image":
        return {"source": "video_container", "exif_present": "false"}

    try:
        with Image.open(file_path) as img:
            exif = img.getexif()
            if not exif:
                return {"exif_present": "false"}

            tag_names = ExifTags.TAGS
            summary: dict[str, str | float | None] = {"exif_present": "true"}
            for tag_id, value in exif.items():
                name = tag_names.get(tag_id)
                if name == "Make" and isinstance(value, str):
                    summary["camera_make"] = value.strip()
                elif name == "Model" and isinstance(value, str):
                    summary["camera_model"] = value.strip()
                elif name == "DateTimeOriginal" and isinstance(value, str):
                    summary["datetime_original"] = value.strip()

            gps_ifd = exif.get_ifd(0x8825) if hasattr(exif, "get_ifd") else None
            if isinstance(gps_ifd, dict) and gps_ifd:
                gps_named = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
                lat = _dms_to_decimal(gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef"))
                lon = _dms_to_decimal(gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef"))
                alt = _rational_to_float(gps_named.get("GPSAltitude"))
                if lat is not None and lon is not None:
                    summary["exif_lat"] = lat
                    summary["exif_lon"] = lon
                if alt is not None:
                    summary["exif_altitude_m"] = round(alt, 2)
            return summary
    except Exception:
        return {"exif_present": "false"}


def sample_media_frames(
    file_path: Path,
    media_kind: MediaKind,
    frame_stride: int,
    max_frames: int,
) -> tuple[list[SampledFrame], int]:
    """Decode an image or sample frames from a video without exceeding max_frames."""
    if media_kind == "image":
        bgr = cv2.imread(str(file_path), cv2.IMREAD_COLOR)
        if bgr is None:
            with Image.open(file_path) as pil_img:
                rgb = np.array(pil_img.convert("RGB"))
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        return [SampledFrame(frame_index=0, timestamp_sec=0.0, bgr=bgr)], 1

    cap = cv2.VideoCapture(str(file_path))
    if not cap.isOpened():
        raise ValueError("Unable to open video stream for analysis.")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    sampled: list[SampledFrame] = []
    frame_idx = 0
    try:
        while len(sampled) < max_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            if frame_idx % frame_stride == 0:
                timestamp = round(frame_idx / fps, 3) if fps > 0.0 else float(frame_idx)
                sampled.append(
                    SampledFrame(frame_index=frame_idx, timestamp_sec=timestamp, bgr=frame)
                )
            frame_idx += 1
    finally:
        cap.release()

    if not sampled:
        raise ValueError("Video file yielded zero decodable frames.")
    return sampled, frame_idx


def _build_hog_detector() -> cv2.HOGDescriptor:
    hog = cv2.HOGDescriptor()
    hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    return hog


def _detect_people_hog(
    hog: cv2.HOGDescriptor,
    frame: SampledFrame,
) -> list[DetectionRecord]:
    """Run OpenCV's built-in HOG+SVM pedestrian detector on a frame."""
    h, w = frame.bgr.shape[:2]
    if w < 64 or h < 128:
        return []

    scale_factor = 1.0
    proc = frame.bgr
    if w > 960:
        scale_factor = w / 960.0
        proc = cv2.resize(frame.bgr, (960, int(round(h / scale_factor))))

    rects, weights = hog.detectMultiScale(
        proc,
        winStride=(8, 8),
        padding=(8, 8),
        scale=1.05,
    )

    detections: list[DetectionRecord] = []
    for (x, y, rw, rh), raw_weight in zip(rects, weights):
        score = float(raw_weight)
        conf = round(1.0 / (1.0 + math.exp(-score)), 3)
        if conf < 0.55:
            continue
        detections.append(
            DetectionRecord(
                id=str(uuid.uuid4()),
                frame_index=frame.frame_index,
                timestamp_sec=frame.timestamp_sec,
                label="person",
                raw_label="pedestrian_hog",
                confidence=conf,
                method="model",
                model_name="opencv-hog-svm-pedestrian",
                bbox_px=BoundingBoxPx(
                    x_min=round(x * scale_factor, 1),
                    y_min=round(y * scale_factor, 1),
                    x_max=round((x + rw) * scale_factor, 1),
                    y_max=round((y + rh) * scale_factor, 1),
                ),
                notes="Detected by OpenCV HOG+SVM pedestrian model (upright human silhouette).",
            )
        )
    return detections


def _analyze_flood_extent_rule_based(
    frame: SampledFrame,
) -> tuple[np.ndarray, list[DetectionRecord], list[DamageObservation]]:
    """Estimate standing/turbid water regions via deterministic HSV + low-texture rules."""
    hsv = cv2.cvtColor(frame.bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(frame.bgr, cv2.COLOR_BGR2GRAY)

    # Clear/blue-teal water mask and low-texture muddy floodwater mask
    clear_water = cv2.inRange(hsv, np.array([85, 35, 35]), np.array([130, 255, 225]))
    turbid_color = cv2.inRange(hsv, np.array([10, 25, 45]), np.array([32, 145, 185]))

    lap = cv2.Laplacian(gray, cv2.CV_16S, ksize=3)
    low_texture = (np.abs(lap) < 18).astype(np.uint8) * 255
    turbid_water = cv2.bitwise_and(turbid_color, low_texture)

    water_mask = cv2.bitwise_or(clear_water, turbid_water)
    kernel = np.ones((5, 5), np.uint8)
    water_mask = cv2.morphologyEx(water_mask, cv2.MORPH_OPEN, kernel)
    water_mask = cv2.morphologyEx(water_mask, cv2.MORPH_CLOSE, kernel)

    total_pixels = float(water_mask.shape[0] * water_mask.shape[1])
    water_pixels = float(np.count_nonzero(water_mask))
    coverage = round(water_pixels / total_pixels, 4) if total_pixels > 0 else 0.0

    detections: list[DetectionRecord] = []
    observations: list[DamageObservation] = []

    if coverage >= 0.05:
        severity: Literal["low", "moderate", "severe"] = (
            "severe" if coverage >= 0.4 else "moderate" if coverage >= 0.15 else "low"
        )
        observations.append(
            DamageObservation(
                id=str(uuid.uuid4()),
                frame_index=frame.frame_index,
                category="flood_water_extent",
                severity=severity,
                coverage_ratio=coverage,
                method="rule_based",
                description=(
                    f"Rule-based HSV/texture water heuristic covered {coverage * 100:.1f}% "
                    "of frame pixels (not a semantic flood segmentation model)."
                ),
            )
        )

        contours, _ = cv2.findContours(water_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = total_pixels * 0.02
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area:
                continue
            x, y, rw, rh = cv2.boundingRect(contour)
            detections.append(
                DetectionRecord(
                    id=str(uuid.uuid4()),
                    frame_index=frame.frame_index,
                    timestamp_sec=frame.timestamp_sec,
                    label="flooded_area",
                    raw_label="candidate_water_region",
                    confidence=None,
                    method="rule_based",
                    model_name="hsv-texture-water-rule-v1",
                    bbox_px=BoundingBoxPx(
                        x_min=float(x),
                        y_min=float(y),
                        x_max=float(x + rw),
                        y_max=float(y + rh),
                    ),
                    notes="Rule-based color/smoothness candidate water region; verify visually.",
                )
            )

    return water_mask, detections, observations


def _analyze_frame_with_gemini(
    frame: SampledFrame,
    api_key: str,
    model_name: str,
) -> tuple[list[DetectionRecord], list[DamageObservation], str]:
    """Run multimodal detection via Gemini Interactions API when backend key is configured."""
    from google import genai

    ok, encoded = cv2.imencode(".png", frame.bgr)
    if not ok:
        return [], [], model_name
    b64_png = base64.b64encode(encoded.tobytes()).decode("ascii")

    h, w = frame.bgr.shape[:2]
    prompt = (
        "Analyze this aerial/disaster assessment frame. Detect visible objects ONLY if clearly "
        "visible using classes: person, vehicle, building, damage_indicator. Return bounding boxes "
        "in 0..1000 normalized coordinates (ymin, xmin, ymax, xmax) and summarize visible flood "
        "or structural damage observations. Do not invent objects that are not visible."
    )

    client = genai.Client(api_key=api_key)
    candidates = [model_name]
    if model_name != "gemini-3.5-flash-lite":
        candidates.append("gemini-3.5-flash-lite")

    interaction = None
    used_model = model_name
    last_exc: Exception | None = None
    for candidate in candidates:
        try:
            interaction = client.interactions.create(
                model=candidate,
                input=[
                    {"type": "text", "text": prompt},
                    {"type": "image", "data": b64_png, "mime_type": "image/png"},
                ],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _GeminiFrameResponse.model_json_schema(),
                },
                store=False,
            )
            used_model = candidate
            break
        except Exception as exc:
            last_exc = exc

    if interaction is None:
        assert last_exc is not None
        raise last_exc
    if not interaction.output_text:
        return [], [], used_model

    parsed = _GeminiFrameResponse.model_validate_json(interaction.output_text)
    detections = [
        DetectionRecord(
            id=str(uuid.uuid4()),
            frame_index=frame.frame_index,
            timestamp_sec=frame.timestamp_sec,
            label=item.label,
            raw_label=item.raw_label,
            confidence=round(item.confidence, 3),
            method="model",
            model_name=used_model,
            bbox_px=BoundingBoxPx(
                x_min=round((item.xmin / 1000.0) * w, 1),
                y_min=round((item.ymin / 1000.0) * h, 1),
                x_max=round((item.xmax / 1000.0) * w, 1),
                y_max=round((item.ymax / 1000.0) * h, 1),
            ),
            notes=item.notes,
        )
        for item in parsed.detections
    ]
    observations = [
        DamageObservation(
            id=str(uuid.uuid4()),
            frame_index=frame.frame_index,
            category=obs.category,
            severity=obs.severity,
            coverage_ratio=None,
            method="model",
            description=f"[{used_model}] {obs.description}",
        )
        for obs in parsed.damage_observations
    ]
    return detections, observations, used_model


def _draw_annotations(
    bgr: np.ndarray,
    water_mask: np.ndarray,
    detections: list[DetectionRecord],
    frame_index: int,
    backend_label: str,
) -> np.ndarray:
    """Render semi-transparent flood overlay, bounding boxes, and honesty banner."""
    canvas = bgr.copy()
    if np.any(water_mask):
        tint = np.zeros_like(canvas)
        tint[water_mask > 0] = (220, 120, 20)
        canvas = cv2.addWeighted(canvas, 1.0, tint, 0.28, 0.0)

    for det in detections:
        color = _COLOR_MAP.get(det.label, (200, 200, 200))
        x1 = max(0, int(round(det.bbox_px.x_min)))
        y1 = max(0, int(round(det.bbox_px.y_min)))
        x2 = min(canvas.shape[1] - 1, int(round(det.bbox_px.x_max)))
        y2 = min(canvas.shape[0] - 1, int(round(det.bbox_px.y_max)))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

        conf_str = f"{det.confidence:.2f}" if det.confidence is not None else det.method
        caption = f"{det.label} [{conf_str}]"
        text_y = max(18, y1 - 6)
        cv2.putText(
            canvas,
            caption,
            (x1, text_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            color,
            2,
            cv2.LINE_AA,
        )

    banner = f"AEGIS 360 | Frame {frame_index} | {backend_label} | Confidence != Location Accuracy"
    cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 28), (15, 23, 42), -1)
    cv2.putText(
        canvas,
        banner,
        (8, 19),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        (238, 243, 251),
        1,
        cv2.LINE_AA,
    )
    return canvas


def analyze_media_asset(
    *,
    file_path: Path,
    media_kind: MediaKind,
    mission_id: str,
    analysis_id: str,
    output_dir: Path,
    frame_stride: int = 10,
    max_frames: int = 24,
    gemini_api_key: str | None = None,
    gemini_model: str = "gemini-4-hydrogen",
) -> MediaAnalysisResult:
    """Analyze an image or video and write annotated PNG/MP4 outputs inside output_dir."""
    exif_summary = extract_exif_summary(file_path, media_kind)
    sampled, total_sampled = sample_media_frames(file_path, media_kind, frame_stride, max_frames)
    height, width = sampled[0].bgr.shape[:2]

    hog = _build_hog_detector()
    use_gemini = bool(gemini_api_key and gemini_api_key.strip())
    all_detections: list[DetectionRecord] = []
    all_observations: list[DamageObservation] = []
    annotated_frames: list[np.ndarray] = []

    gemini_errors: list[str] = []
    gemini_succeeded = False

    if use_gemini:
        backend_label = f"{gemini_model}+opencv-hog+rule-flood"
        supported = ["person", "vehicle", "building", "flooded_area", "damage_indicator"]
        unsupported: list[str] = []
    else:
        backend_label = "opencv-hog-pedestrian+rule-flood"
        supported = ["person", "flooded_area (rule_based)"]
        unsupported = ["vehicle", "building", "structural_damage"]

    for idx, frame in enumerate(sampled):
        frame_dets = _detect_people_hog(hog, frame)
        water_mask, water_dets, water_obs = _analyze_flood_extent_rule_based(frame)
        frame_dets.extend(water_dets)
        all_observations.extend(water_obs)

        # For efficiency on videos, run optional Gemini vision on up to 3 evenly spaced keyframes.
        if use_gemini and (media_kind == "image" or idx in {0, len(sampled) // 2, len(sampled) - 1}):
            try:
                g_dets, g_obs, used_model = _analyze_frame_with_gemini(
                    frame, api_key=gemini_api_key.strip(), model_name=gemini_model  # type: ignore[union-attr]
                )
                frame_dets.extend(g_dets)
                all_observations.extend(g_obs)
                backend_label = f"{used_model}+opencv-hog+rule-flood"
                gemini_succeeded = True
            except Exception as exc:
                gemini_errors.append(f"Frame {frame.frame_index}: {exc}")

        all_detections.extend(frame_dets)
        annotated_frames.append(
            _draw_annotations(frame.bgr, water_mask, frame_dets, frame.frame_index, backend_label)
        )

    if use_gemini and not gemini_succeeded:
        backend_label = "opencv-hog-pedestrian+rule-flood"
        supported = ["person", "flooded_area (rule_based)"]
        unsupported = ["vehicle", "building", "structural_damage"]

    limits: list[str] = [
        "OpenCV HOG+SVM detects upright pedestrians only and misses small/nadir aerial people, vehicles, and buildings.",
        "Flood water extent uses deterministic HSV/low-texture rules; wet roofs, shadows, or dark asphalt may trigger false positives.",
        "Detection confidence scores measure classifier certainty, NOT geospatial location accuracy.",
    ]
    if not use_gemini:
        limits.append(
            "No backend GEMINI_API_KEY configured; vehicle, building, and structural damage detection are unavailable."
        )
    elif gemini_errors:
        limits.append(
            f"Gemini Vision call reported errors on {len(gemini_errors)} keyframe(s); fell back to local detectors."
        )

    mission_out_dir = (output_dir.resolve() / mission_id).resolve()
    if mission_out_dir.parent != output_dir.resolve():
        raise ValueError("Resolved output directory escaped output root.")
    mission_out_dir.mkdir(parents=True, exist_ok=True)

    preview_name = f"{analysis_id}_preview.png"
    preview_path = (mission_out_dir / preview_name).resolve()
    best_frame_idx = 0
    if all_detections:
        counts: dict[int, int] = {}
        for det in all_detections:
            counts[det.frame_index] = counts.get(det.frame_index, 0) + 1
        top_frame = max(counts, key=lambda k: counts[k])
        for i, f in enumerate(sampled):
            if f.frame_index == top_frame:
                best_frame_idx = i
                break

    cv2.imwrite(str(preview_path), annotated_frames[best_frame_idx])
    preview_rel = f"{mission_id}/{preview_name}"

    if media_kind == "image":
        annotated_name = f"{analysis_id}.png"
        annotated_path = (mission_out_dir / annotated_name).resolve()
        cv2.imwrite(str(annotated_path), annotated_frames[0])
        annotated_content_type = "image/png"
        annotated_kind: MediaKind = "image"
    else:
        annotated_name = f"{analysis_id}.mp4"
        annotated_path = (mission_out_dir / annotated_name).resolve()
        writer = cv2.VideoWriter(
            str(annotated_path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            2.0,
            (width, height),
        )
        if not writer.isOpened():
            raise ValueError("Failed to initialize MP4 VideoWriter for annotated output.")
        try:
            for ann_frame in annotated_frames:
                writer.write(ann_frame)
        finally:
            writer.release()
        annotated_content_type = "video/mp4"
        annotated_kind = "video"

    return MediaAnalysisResult(
        detector_backend=backend_label,
        supported_classes=supported,
        unsupported_classes=unsupported,
        model_limits=limits,
        frames_processed=len(sampled),
        total_frames_sampled=total_sampled,
        frame_width_px=width,
        frame_height_px=height,
        annotated_media_kind=annotated_kind,
        annotated_content_type=annotated_content_type,
        annotated_rel_path=f"{mission_id}/{annotated_name}",
        preview_rel_path=preview_rel,
        exif_summary=exif_summary,
        detections=all_detections,
        damage_observations=all_observations,
    )
