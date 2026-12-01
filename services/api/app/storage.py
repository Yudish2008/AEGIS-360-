"""SQLite persistence and safe UUID-keyed filesystem storage for AEGIS 360."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from services.api.app.schemas import (
    AccuracyEvaluationRecord,
    AdvisoryResponsePackage,
    AnalysisRunRecord,
    AuditEventRecord,
    DamageObservation,
    DetectionRecord,
    HumanReviewRequest,
    MediaAssetRecord,
    MediaMetadata,
    MissionCreateRequest,
    MissionGeographicContext,
    MissionRecord,
    SessionUser,
)
from services.api.app.validation import ValidatedUpload
from services.worker.media_analyzer import MediaAnalysisResult


class AegisRepository:
    """Manages mission, media asset, analysis run, and audit records in SQLite."""

    def __init__(
        self,
        db_path: Path,
        upload_dir: Path,
        output_dir: Path | None = None,
    ) -> None:
        self.db_path = db_path
        self.upload_dir = upload_dir.resolve()
        self.output_dir = (output_dir or (upload_dir.parent / "outputs")).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    salt_hex TEXT NOT NULL,
                    password_hash_hex TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS missions (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    disaster_type TEXT NOT NULL,
                    region_label TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS media_assets (
                    id TEXT PRIMARY KEY,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    original_filename TEXT NOT NULL,
                    stored_rel_path TEXT NOT NULL,
                    media_kind TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    uploaded_by TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS analysis_runs (
                    id TEXT PRIMARY KEY,
                    asset_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    annotated_rel_path TEXT NOT NULL,
                    preview_rel_path TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL,
                    role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    details TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS accuracy_evaluations (
                    id TEXT PRIMARY KEY,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    payload_json TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mission_contexts (
                    mission_id TEXT PRIMARY KEY REFERENCES missions(id) ON DELETE CASCADE,
                    payload_json TEXT NOT NULL,
                    updated_by TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS advisory_plans (
                    id TEXT PRIMARY KEY,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    payload_json TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );
                """
            )

    def create_registered_user(
        self,
        *,
        username: str,
        display_name: str,
        role: str,
        salt_hex: str,
        password_hash_hex: str,
    ) -> SessionUser:
        normalized = username.strip().lower()
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    username, display_name, role, salt_hex, password_hash_hex, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized,
                    display_name.strip(),
                    role,
                    salt_hex,
                    password_hash_hex,
                    created_at,
                ),
            )
        return SessionUser(
            username=normalized,
            role=role,  # type: ignore[arg-type]
            display_name=display_name.strip(),
        )

    def get_registered_user(
        self, username: str
    ) -> tuple[SessionUser, str, str] | None:
        normalized = username.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT username, display_name, role, salt_hex, password_hash_hex
                FROM users
                WHERE username = ?
                """,
                (normalized,),
            ).fetchone()
        if row is None:
            return None
        user = SessionUser(
            username=row["username"],
            role=row["role"],
            display_name=row["display_name"],
        )
        return user, row["salt_hex"], row["password_hash_hex"]

    def create_mission(self, payload: MissionCreateRequest, actor: str) -> MissionRecord:
        mission_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO missions (id, name, disaster_type, region_label, created_by, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    mission_id,
                    payload.name.strip(),
                    payload.disaster_type.strip(),
                    payload.region_label.strip(),
                    actor,
                    created_at.isoformat(),
                ),
            )
        return MissionRecord(
            id=mission_id,
            name=payload.name.strip(),
            disaster_type=payload.disaster_type.strip(),
            region_label=payload.region_label.strip(),
            created_by=actor,
            created_at_utc=created_at,
            asset_count=0,
        )

    def list_missions(self) -> list[MissionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.*, COUNT(a.id) AS asset_count
                FROM missions m
                LEFT JOIN media_assets a ON a.mission_id = m.id
                GROUP BY m.id
                ORDER BY m.created_at_utc DESC
                """
            ).fetchall()
        return [self._row_to_mission(row) for row in rows]

    def get_mission(self, mission_id: str) -> MissionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT m.*, COUNT(a.id) AS asset_count
                FROM missions m
                LEFT JOIN media_assets a ON a.mission_id = m.id
                WHERE m.id = ?
                GROUP BY m.id
                """,
                (mission_id,),
            ).fetchone()
        return self._row_to_mission(row) if row is not None else None

    def store_media_asset(
        self,
        mission_id: str,
        upload: ValidatedUpload,
        metadata: MediaMetadata,
        actor: str,
    ) -> MediaAssetRecord:
        asset_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc)
        mission_dir = (self.upload_dir / mission_id).resolve()
        if mission_dir.parent != self.upload_dir:
            raise ValueError("Resolved mission directory escaped upload root.")
        mission_dir.mkdir(parents=True, exist_ok=True)

        stored_name = f"{asset_id}{upload.extension}"
        target_path = (mission_dir / stored_name).resolve()
        if target_path.parent != mission_dir:
            raise ValueError("Resolved asset path escaped mission directory.")
        target_path.write_bytes(upload.raw_bytes)

        rel_path = f"{mission_id}/{stored_name}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO media_assets (
                    id, mission_id, original_filename, stored_rel_path, media_kind,
                    content_type, size_bytes, sha256, metadata_json, uploaded_by, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    mission_id,
                    upload.original_filename,
                    rel_path,
                    upload.media_kind,
                    upload.content_type,
                    len(upload.raw_bytes),
                    upload.sha256,
                    metadata.model_dump_json(),
                    actor,
                    created_at.isoformat(),
                ),
            )

        return MediaAssetRecord(
            id=asset_id,
            mission_id=mission_id,
            original_filename=upload.original_filename,
            media_kind=upload.media_kind,
            content_type=upload.content_type,
            size_bytes=len(upload.raw_bytes),
            sha256=upload.sha256,
            metadata=metadata,
            uploaded_by=actor,
            created_at_utc=created_at,
        )

    def list_mission_assets(self, mission_id: str) -> list[MediaAssetRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM media_assets
                WHERE mission_id = ?
                ORDER BY created_at_utc DESC
                """,
                (mission_id,),
            ).fetchall()
        return [self._row_to_asset(row) for row in rows]

    def get_asset(self, asset_id: str) -> MediaAssetRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM media_assets WHERE id = ?",
                (asset_id,),
            ).fetchone()
        return self._row_to_asset(row) if row is not None else None

    def get_asset_file_path(self, asset_id: str) -> Path | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT stored_rel_path FROM media_assets WHERE id = ?",
                (asset_id,),
            ).fetchone()
        if row is None:
            return None
        resolved = (self.upload_dir / row["stored_rel_path"]).resolve()
        if not resolved.is_relative_to(self.upload_dir):
            raise ValueError("Stored asset path escaped upload root.")
        return resolved

    def save_analysis_run(
        self,
        asset: MediaAssetRecord,
        analysis_id: str,
        result: MediaAnalysisResult,
        actor: str,
    ) -> AnalysisRunRecord:
        created_at = datetime.now(timezone.utc)
        record = AnalysisRunRecord(
            id=analysis_id,
            asset_id=asset.id,
            mission_id=asset.mission_id,
            detector_backend=result.detector_backend,
            supported_classes=result.supported_classes,
            unsupported_classes=result.unsupported_classes,
            model_limits=result.model_limits,
            frames_processed=result.frames_processed,
            total_frames_sampled=result.total_frames_sampled,
            frame_width_px=result.frame_width_px,
            frame_height_px=result.frame_height_px,
            annotated_media_kind=result.annotated_media_kind,
            annotated_content_type=result.annotated_content_type,
            exif_summary=result.exif_summary,
            detections=[DetectionRecord.model_validate(d) for d in result.detections],
            damage_observations=[
                DamageObservation.model_validate(o) for o in result.damage_observations
            ],
            created_by=actor,
            created_at_utc=created_at,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO analysis_runs (
                    id, asset_id, mission_id, annotated_rel_path, preview_rel_path,
                    payload_json, created_by, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    asset.id,
                    asset.mission_id,
                    result.annotated_rel_path,
                    result.preview_rel_path,
                    record.model_dump_json(),
                    actor,
                    created_at.isoformat(),
                ),
            )
        return record

    def get_latest_analysis_for_asset(
        self, asset_id: str
    ) -> tuple[AnalysisRunRecord, Path, Path] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT payload_json, annotated_rel_path, preview_rel_path
                FROM analysis_runs
                WHERE asset_id = ?
                ORDER BY created_at_utc DESC
                LIMIT 1
                """,
                (asset_id,),
            ).fetchone()
        if row is None:
            return None

        record = AnalysisRunRecord.model_validate_json(row["payload_json"])
        annotated_path = (self.output_dir / row["annotated_rel_path"]).resolve()
        preview_path = (self.output_dir / row["preview_rel_path"]).resolve()
        if not annotated_path.is_relative_to(self.output_dir) or not preview_path.is_relative_to(
            self.output_dir
        ):
            raise ValueError("Resolved analysis artifact escaped output root.")
        return record, annotated_path, preview_path

    def list_latest_analyses_for_mission(
        self, mission_id: str
    ) -> list[tuple[MediaAssetRecord, AnalysisRunRecord]]:
        assets = self.list_mission_assets(mission_id)
        results: list[tuple[MediaAssetRecord, AnalysisRunRecord]] = []
        for asset in assets:
            latest = self.get_latest_analysis_for_asset(asset.id)
            if latest is not None:
                results.append((asset, latest[0]))
        return results

    def save_accuracy_evaluation(self, record: AccuracyEvaluationRecord) -> AccuracyEvaluationRecord:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO accuracy_evaluations (
                    id, mission_id, payload_json, created_by, created_at_utc
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.mission_id,
                    record.model_dump_json(),
                    record.created_by,
                    record.created_at_utc.isoformat(),
                ),
            )
        return record

    def get_latest_accuracy_evaluation(self, mission_id: str) -> AccuracyEvaluationRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT payload_json
                FROM accuracy_evaluations
                WHERE mission_id = ?
                ORDER BY created_at_utc DESC
                LIMIT 1
                """,
                (mission_id,),
            ).fetchone()
        if row is None:
            return None
        return AccuracyEvaluationRecord.model_validate_json(row["payload_json"])

    def upsert_mission_context(
        self, context: MissionGeographicContext
    ) -> MissionGeographicContext:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mission_contexts (mission_id, payload_json, updated_by, updated_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(mission_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_by = excluded.updated_by,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (
                    context.mission_id,
                    context.model_dump_json(),
                    context.updated_by,
                    context.updated_at_utc.isoformat(),
                ),
            )
        return context

    def get_mission_context(self, mission_id: str) -> MissionGeographicContext | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM mission_contexts WHERE mission_id = ?",
                (mission_id,),
            ).fetchone()
        if row is None:
            return None
        return MissionGeographicContext.model_validate_json(row["payload_json"])

    def save_advisory_plan(self, package: AdvisoryResponsePackage) -> AdvisoryResponsePackage:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO advisory_plans (id, mission_id, payload_json, created_by, created_at_utc)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    package.id,
                    package.mission_id,
                    package.model_dump_json(),
                    package.created_by,
                    package.created_at_utc.isoformat(),
                ),
            )
        return package

    def list_advisory_plans(self, mission_id: str) -> list[AdvisoryResponsePackage]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload_json
                FROM advisory_plans
                WHERE mission_id = ?
                ORDER BY created_at_utc DESC
                """,
                (mission_id,),
            ).fetchall()
        return [AdvisoryResponsePackage.model_validate_json(r["payload_json"]) for r in rows]

    def review_advisory_plan(
        self,
        plan_id: str,
        review: HumanReviewRequest,
        reviewer: str,
    ) -> AdvisoryResponsePackage | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM advisory_plans WHERE id = ?",
                (plan_id,),
            ).fetchone()
            if row is None:
                return None
            package = AdvisoryResponsePackage.model_validate_json(row["payload_json"])
            updated = package.model_copy(
                update={
                    "review_status": review.decision,
                    "reviewed_by": reviewer,
                    "review_notes": review.review_notes.strip(),
                    "reviewed_at_utc": datetime.now(timezone.utc),
                }
            )
            conn.execute(
                "UPDATE advisory_plans SET payload_json = ? WHERE id = ?",
                (updated.model_dump_json(), plan_id),
            )
        return updated

    def record_audit_event(
        self,
        actor: str,
        role: str,
        action: str,
        resource_type: str,
        resource_id: str,
        outcome: str,
        details: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_events (
                    actor, role, action, resource_type, resource_id, outcome, details, timestamp_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    actor,
                    role,
                    action,
                    resource_type,
                    resource_id,
                    outcome,
                    details,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def list_audit_events(self, limit: int = 100) -> list[AuditEventRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            AuditEventRecord(
                id=row["id"],
                actor=row["actor"],
                role=row["role"],
                action=row["action"],
                resource_type=row["resource_type"],
                resource_id=row["resource_id"],
                outcome=row["outcome"],
                details=row["details"],
                timestamp_utc=datetime.fromisoformat(row["timestamp_utc"]),
            )
            for row in rows
        ]

    @staticmethod
    def _row_to_mission(row: sqlite3.Row) -> MissionRecord:
        return MissionRecord(
            id=row["id"],
            name=row["name"],
            disaster_type=row["disaster_type"],
            region_label=row["region_label"],
            created_by=row["created_by"],
            created_at_utc=datetime.fromisoformat(row["created_at_utc"]),
            asset_count=int(row["asset_count"]),
        )

    @staticmethod
    def _row_to_asset(row: sqlite3.Row) -> MediaAssetRecord:
        return MediaAssetRecord(
            id=row["id"],
            mission_id=row["mission_id"],
            original_filename=row["original_filename"],
            media_kind=row["media_kind"],
            content_type=row["content_type"],
            size_bytes=int(row["size_bytes"]),
            sha256=row["sha256"],
            metadata=MediaMetadata.model_validate(json.loads(row["metadata_json"])),
            uploaded_by=row["uploaded_by"],
            created_at_utc=datetime.fromisoformat(row["created_at_utc"]),
        )


Stage2Repository = AegisRepository
