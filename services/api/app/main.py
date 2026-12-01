"""FastAPI entrypoint for AEGIS 360 (Stage 5: Response Support)."""

import uuid
from datetime import datetime, timezone
from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from services.api.app.config import Settings, get_settings
from services.api.app.schemas import (
    AccuracyEvaluationRecord,
    AccuracyEvaluationRequest,
    AdvisoryResponsePackage,
    AnalysisRequest,
    AnalysisRunRecord,
    AuditEventRecord,
    CapabilitiesResponse,
    CapabilityItem,
    GeoreferencedDetectionRecord,
    HealthResponse,
    HumanReviewRequest,
    LoginRequest,
    LoginResponse,
    MediaAssetRecord,
    MissionContextUpsertRequest,
    MissionCreateRequest,
    MissionGeographicContext,
    MissionGeospatialSummary,
    MissionRecord,
    RegisterRequest,
    SessionUser,
)
from services.api.app.security import (
    authenticate_user,
    get_current_user,
    hash_new_password,
    is_builtin_username,
    issue_access_token,
    require_roles,
    verify_stored_password,
)
from services.api.app.storage import AegisRepository
from services.api.app.validation import parse_and_assess_metadata, read_and_validate_upload
from services.worker import (
    analyze_media_asset,
    build_synthetic_demo_context,
    context_from_upsert,
    evaluate_against_ground_truth,
    generate_advisory_response_package,
    georeference_detection,
    get_worker_status,
    records_to_csv,
    records_to_geojson,
)

CURRENT_STAGE = 6

STAGE_CAPABILITIES: tuple[CapabilityItem, ...] = (
    CapabilityItem(
        id="foundation",
        name="Application Shell & Health Telemetry",
        stage=1,
        implemented=True,
        mode="live",
        notes="FastAPI service, worker readiness stub, and React UI shell are active.",
    ),
    CapabilityItem(
        id="data-security",
        name="Mission Records, Upload Validation & Auth",
        stage=2,
        implemented=True,
        mode="live",
        notes="Signed bearer auth, role checks, SQLite persistence, magic-byte validation, and audit logs.",
    ),
    CapabilityItem(
        id="media-analysis",
        name="Image/Video Detection & Annotated Outputs",
        stage=3,
        implemented=True,
        mode="live",
        notes=(
            "EXIF inspection, OpenCV HOG pedestrian detection, rule-based flood/water extent, "
            "optional backend Gemini Vision, and annotated PNG/MP4 output."
        ),
    ),
    CapabilityItem(
        id="geospatial-assessment",
        name="Georeferencing, Map & GeoJSON/CSV Export",
        stage=4,
        implemented=True,
        mode="live",
        notes=(
            "Pinhole+GNSS+attitude projection with uncertainty reporting, GeoJSON/CSV exports, "
            "and Haversine ground-truth evaluation against the <= 10 m target."
        ),
    ),
    CapabilityItem(
        id="response-support",
        name="Traceable Advisory Response Plans",
        stage=5,
        implemented=True,
        mode="live",
        notes=(
            "4-step traceable evidence-to-context workflow comparing hypothetical response options "
            "with mandatory human review and non-certification guardrails."
        ),
    ),
    CapabilityItem(
        id="review-demo-readiness",
        name="Deployment Packaging, E2E Checks & Demo Readiness",
        stage=6,
        implemented=True,
        mode="live",
        notes=(
            "Docker/Compose packaging, optional production static UI serving, accessibility polish, "
            "synthetic demo generator, and full E2E verification."
        ),
    ),
)


def _compute_mission_geospatial_records(
    repo: AegisRepository,
    mission_id: str,
) -> list[GeoreferencedDetectionRecord]:
    analyzed_pairs = repo.list_latest_analyses_for_mission(mission_id)
    records: list[GeoreferencedDetectionRecord] = []
    for asset, analysis in analyzed_pairs:
        for det in analysis.detections:
            records.append(georeference_detection(det, asset, analysis))
    return records


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = custom_settings or get_settings()
    repo = AegisRepository(
        db_path=settings.db_path,
        upload_dir=settings.upload_dir,
        output_dir=settings.output_dir,
    )

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AEGIS 360 Disaster Assessment & Advisory Response API",
    )

    if custom_settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check() -> HealthResponse:
        worker = get_worker_status()
        return HealthResponse(
            status="ok" if worker.ready else "degraded",
            service=settings.app_name,
            version=settings.app_version,
            stage=CURRENT_STAGE,
            worker_ready=worker.ready,
            timestamp_utc=datetime.now(timezone.utc),
        )

    @app.get(
        "/api/v1/system/capabilities",
        response_model=CapabilitiesResponse,
        tags=["system"],
    )
    def system_capabilities() -> CapabilitiesResponse:
        return CapabilitiesResponse(
            current_stage=CURRENT_STAGE,
            capabilities=list(STAGE_CAPABILITIES),
        )

    @app.post(
        "/api/v1/auth/register",
        response_model=LoginResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["auth"],
    )
    def register(payload: RegisterRequest) -> LoginResponse:
        normalized = payload.username.strip().lower()
        if is_builtin_username(normalized) or repo.get_registered_user(normalized) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Username '{normalized}' is already taken.",
            )
        salt_hex, password_hash_hex = hash_new_password(payload.password)
        user = repo.create_registered_user(
            username=normalized,
            display_name=payload.display_name,
            role=payload.role,
            salt_hex=salt_hex,
            password_hash_hex=password_hash_hex,
        )
        token, expires_at = issue_access_token(user, settings)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="auth.register",
            resource_type="user",
            resource_id=user.username,
            outcome="success",
            details=f"Registered new {user.role} account.",
        )
        return LoginResponse(
            access_token=token,
            expires_at_utc=expires_at,
            user=user,
        )

    @app.post("/api/v1/auth/login", response_model=LoginResponse, tags=["auth"])
    def login(payload: LoginRequest) -> LoginResponse:
        user: SessionUser | None = None
        registered = repo.get_registered_user(payload.username)
        if registered is not None:
            reg_user, salt_hex, password_hash_hex = registered
            if verify_stored_password(payload.password, salt_hex, password_hash_hex):
                user = reg_user
        else:
            user = authenticate_user(payload.username, payload.password)

        if user is None:
            repo.record_audit_event(
                actor=payload.username.strip().lower(),
                role="anonymous",
                action="auth.login",
                resource_type="session",
                resource_id="-",
                outcome="denied",
                details="Invalid username or password.",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials.",
            )
        token, expires_at = issue_access_token(user, settings)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="auth.login",
            resource_type="session",
            resource_id=user.username,
            outcome="success",
            details="Issued signed bearer token.",
        )
        return LoginResponse(
            access_token=token,
            expires_at_utc=expires_at,
            user=user,
        )

    @app.get("/api/v1/auth/me", response_model=SessionUser, tags=["auth"])
    def auth_me(user: SessionUser = Depends(get_current_user)) -> SessionUser:
        return user

    @app.post(
        "/api/v1/missions",
        response_model=MissionRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["missions"],
    )
    def create_mission(
        payload: MissionCreateRequest,
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> MissionRecord:
        mission = repo.create_mission(payload, actor=user.username)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="mission.create",
            resource_type="mission",
            resource_id=mission.id,
            outcome="success",
            details=f"Created mission '{mission.name}' ({mission.disaster_type}).",
        )
        return mission

    @app.get("/api/v1/missions", response_model=list[MissionRecord], tags=["missions"])
    def list_missions() -> list[MissionRecord]:
        return repo.list_missions()

    @app.get(
        "/api/v1/missions/{mission_id}",
        response_model=MissionRecord,
        tags=["missions"],
    )
    def get_mission(mission_id: str) -> MissionRecord:
        mission = repo.get_mission(mission_id)
        if mission is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        return mission

    @app.post(
        "/api/v1/missions/{mission_id}/media",
        response_model=MediaAssetRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["media"],
    )
    async def upload_mission_media(
        mission_id: str,
        file: UploadFile = File(...),
        metadata_json: str | None = Form(default=None),
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> MediaAssetRecord:
        mission = repo.get_mission(mission_id)
        if mission is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

        metadata = parse_and_assess_metadata(metadata_json)
        validated = await read_and_validate_upload(file, max_bytes=settings.max_upload_bytes)
        asset = repo.store_media_asset(
            mission_id=mission_id,
            upload=validated,
            metadata=metadata,
            actor=user.username,
        )
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="media.upload",
            resource_type="media_asset",
            resource_id=asset.id,
            outcome="success",
            details=(
                f"Stored {asset.media_kind} ({asset.size_bytes} bytes, "
                f"metadata_status={asset.metadata.metadata_status})."
            ),
        )
        return asset

    @app.get(
        "/api/v1/missions/{mission_id}/media",
        response_model=list[MediaAssetRecord],
        tags=["media"],
    )
    def list_mission_media(mission_id: str) -> list[MediaAssetRecord]:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        return repo.list_mission_assets(mission_id)

    @app.get(
        "/api/v1/media/{asset_id}",
        response_model=MediaAssetRecord,
        tags=["media"],
    )
    def get_media_asset(asset_id: str) -> MediaAssetRecord:
        asset = repo.get_asset(asset_id)
        if asset is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media asset not found.")
        return asset

    @app.post(
        "/api/v1/media/{asset_id}/analyze",
        response_model=AnalysisRunRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["analysis"],
    )
    def analyze_media(
        asset_id: str,
        options: AnalysisRequest | None = Body(default=None),
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> AnalysisRunRecord:
        asset = repo.get_asset(asset_id)
        file_path = repo.get_asset_file_path(asset_id)
        if asset is None or file_path is None or not file_path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media asset not found.")

        params = options or AnalysisRequest()
        analysis_id = str(uuid.uuid4())
        try:
            result = analyze_media_asset(
                file_path=file_path,
                media_kind=asset.media_kind,
                mission_id=asset.mission_id,
                analysis_id=analysis_id,
                output_dir=repo.output_dir,
                frame_stride=params.frame_stride,
                max_frames=params.max_frames,
                gemini_api_key=settings.gemini_api_key,
                gemini_model=settings.gemini_vision_model,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        record = repo.save_analysis_run(asset=asset, analysis_id=analysis_id, result=result, actor=user.username)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="media.analyze",
            resource_type="analysis_run",
            resource_id=record.id,
            outcome="success",
            details=(
                f"Backend={record.detector_backend}, frames={record.frames_processed}, "
                f"detections={len(record.detections)}."
            ),
        )
        return record

    @app.get(
        "/api/v1/media/{asset_id}/analysis",
        response_model=AnalysisRunRecord,
        tags=["analysis"],
    )
    def get_media_analysis(asset_id: str) -> AnalysisRunRecord:
        found = repo.get_latest_analysis_for_asset(asset_id)
        if found is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No analysis run found for this media asset.",
            )
        return found[0]

    @app.get("/api/v1/media/{asset_id}/annotated", tags=["analysis"])
    def download_annotated_media(asset_id: str) -> FileResponse:
        found = repo.get_latest_analysis_for_asset(asset_id)
        if found is None or not found[1].exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Annotated media output not found.",
            )
        record, annotated_path, _ = found
        return FileResponse(
            path=annotated_path,
            media_type=record.annotated_content_type,
            filename=annotated_path.name,
        )

    @app.get("/api/v1/media/{asset_id}/annotated-preview", tags=["analysis"])
    def get_annotated_preview(asset_id: str) -> FileResponse:
        found = repo.get_latest_analysis_for_asset(asset_id)
        if found is None or not found[2].exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Annotated preview image not found.",
            )
        return FileResponse(
            path=found[2],
            media_type="image/png",
            filename=found[2].name,
        )

    @app.get(
        "/api/v1/missions/{mission_id}/geospatial",
        response_model=MissionGeospatialSummary,
        tags=["geospatial"],
    )
    def get_mission_geospatial(mission_id: str) -> MissionGeospatialSummary:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

        records = _compute_mission_geospatial_records(repo, mission_id)
        georef_count = sum(1 for r in records if r.location is not None)
        return MissionGeospatialSummary(
            mission_id=mission_id,
            total_detections=len(records),
            georeferenced_count=georef_count,
            uncalibrated_count=len(records) - georef_count,
            records=records,
            latest_accuracy_eval=repo.get_latest_accuracy_evaluation(mission_id),
        )

    @app.post(
        "/api/v1/missions/{mission_id}/evaluate-accuracy",
        response_model=AccuracyEvaluationRecord,
        status_code=status.HTTP_201_CREATED,
        tags=["geospatial"],
    )
    def evaluate_mission_accuracy(
        mission_id: str,
        payload: AccuracyEvaluationRequest,
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> AccuracyEvaluationRecord:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

        records = _compute_mission_geospatial_records(repo, mission_id)
        matches, mean_err, max_err, rmse, meets_target, note = evaluate_against_ground_truth(
            records, payload.points
        )
        eval_record = AccuracyEvaluationRecord(
            id=str(uuid.uuid4()),
            mission_id=mission_id,
            evaluated_count=len(matches),
            target_threshold_m=10.0,
            mean_error_m=mean_err,
            max_error_m=max_err,
            rmse_m=rmse,
            meets_10m_target=meets_target,
            matches=matches,
            notes=note,
            created_by=user.username,
            created_at_utc=datetime.now(timezone.utc),
        )
        repo.save_accuracy_evaluation(eval_record)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="geospatial.evaluate_accuracy",
            resource_type="accuracy_evaluation",
            resource_id=eval_record.id,
            outcome="success",
            details=note,
        )
        return eval_record

    @app.get("/api/v1/missions/{mission_id}/export.geojson", tags=["geospatial"])
    def export_mission_geojson(mission_id: str) -> Response:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        records = _compute_mission_geospatial_records(repo, mission_id)
        body = records_to_geojson(mission_id, records)
        return Response(
            content=body,
            media_type="application/geo+json",
            headers={
                "Content-Disposition": f'attachment; filename="aegis360-{mission_id}.geojson"'
            },
        )

    @app.get("/api/v1/missions/{mission_id}/export.csv", tags=["geospatial"])
    def export_mission_csv(mission_id: str) -> Response:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        records = _compute_mission_geospatial_records(repo, mission_id)
        body = records_to_csv(records)
        return Response(
            content=body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="aegis360-{mission_id}.csv"'
            },
        )

    @app.put(
        "/api/v1/missions/{mission_id}/context",
        response_model=MissionGeographicContext,
        tags=["response"],
    )
    def upsert_mission_context(
        mission_id: str,
        payload: MissionContextUpsertRequest,
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> MissionGeographicContext:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        ctx = context_from_upsert(mission_id, payload, actor=user.username)
        repo.upsert_mission_context(ctx)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="response.context_upsert",
            resource_type="mission_context",
            resource_id=mission_id,
            outcome="success",
            details=f"Saved GIS context (synthetic={ctx.is_synthetic_demo}).",
        )
        return ctx

    @app.post(
        "/api/v1/missions/{mission_id}/context/synthetic-demo",
        response_model=MissionGeographicContext,
        status_code=status.HTTP_201_CREATED,
        tags=["response"],
    )
    def create_synthetic_demo_context(
        mission_id: str,
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> MissionGeographicContext:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        records = _compute_mission_geospatial_records(repo, mission_id)
        first_located = next((r for r in records if r.location is not None), None)
        if first_located is not None and first_located.location is not None:
            anchor_lat = first_located.location.lat
            anchor_lon = first_located.location.lon
        else:
            # Explicit synthetic fallback coordinate when no georeferenced detections exist yet
            anchor_lat, anchor_lon = 12.9716, 77.5946
        ctx = build_synthetic_demo_context(
            mission_id=mission_id,
            anchor_lat=anchor_lat,
            anchor_lon=anchor_lon,
            actor=user.username,
        )
        repo.upsert_mission_context(ctx)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="response.context_synthetic_demo",
            resource_type="mission_context",
            resource_id=mission_id,
            outcome="success",
            details=f"Loaded synthetic demo GIS context around ({anchor_lat}, {anchor_lon}).",
        )
        return ctx

    @app.get(
        "/api/v1/missions/{mission_id}/context",
        response_model=MissionGeographicContext,
        tags=["response"],
    )
    def get_mission_context(mission_id: str) -> MissionGeographicContext:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        ctx = repo.get_mission_context(mission_id)
        if ctx is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No geographic context recorded for this mission.",
            )
        return ctx

    @app.post(
        "/api/v1/missions/{mission_id}/response-plans/generate",
        response_model=AdvisoryResponsePackage,
        status_code=status.HTTP_201_CREATED,
        tags=["response"],
    )
    def generate_response_plans(
        mission_id: str,
        user: SessionUser = Depends(require_roles("operator", "admin")),
    ) -> AdvisoryResponsePackage:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

        assets = repo.list_mission_assets(mission_id)
        analyses = repo.list_latest_analyses_for_mission(mission_id)
        georef_records = _compute_mission_geospatial_records(repo, mission_id)
        context = repo.get_mission_context(mission_id)
        latest_eval = repo.get_latest_accuracy_evaluation(mission_id)

        package = generate_advisory_response_package(
            mission_id=mission_id,
            assets=assets,
            analyses=analyses,
            georef_records=georef_records,
            context=context,
            latest_accuracy_eval=latest_eval,
            actor=user.username,
            gemini_api_key=settings.gemini_api_key,
            gemini_model=settings.gemini_vision_model,
        )
        repo.save_advisory_plan(package)
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="response.plan_generate",
            resource_type="advisory_plan",
            resource_id=package.id,
            outcome="success",
            details=(
                f"Generated {len(package.options)} advisory options "
                f"(mode={package.generation_mode}, review_status={package.review_status})."
            ),
        )
        return package

    @app.get(
        "/api/v1/missions/{mission_id}/response-plans",
        response_model=list[AdvisoryResponsePackage],
        tags=["response"],
    )
    def list_response_plans(mission_id: str) -> list[AdvisoryResponsePackage]:
        if repo.get_mission(mission_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
        return repo.list_advisory_plans(mission_id)

    @app.post(
        "/api/v1/response-plans/{plan_id}/review",
        response_model=AdvisoryResponsePackage,
        tags=["response"],
    )
    def review_response_plan(
        plan_id: str,
        payload: HumanReviewRequest,
        user: SessionUser = Depends(require_roles("reviewer", "admin")),
    ) -> AdvisoryResponsePackage:
        updated = repo.review_advisory_plan(plan_id, payload, reviewer=user.username)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Advisory response package not found.",
            )
        repo.record_audit_event(
            actor=user.username,
            role=user.role,
            action="response.plan_review",
            resource_type="advisory_plan",
            resource_id=plan_id,
            outcome="success",
            details=f"Human review decision='{updated.review_status}': {updated.review_notes}",
        )
        return updated

    @app.get(
        "/api/v1/audit",
        response_model=list[AuditEventRecord],
        tags=["audit"],
    )
    def list_audit_events(
        limit: int = 50,
        _: SessionUser = Depends(require_roles("reviewer", "admin")),
    ) -> list[AuditEventRecord]:
        bounded_limit = max(1, min(limit, 200))
        return repo.list_audit_events(limit=bounded_limit)

    if settings.serve_static and settings.static_dir.exists():
        app.mount(
            "/",
            StaticFiles(directory=str(settings.static_dir), html=True),
            name="web-ui",
        )

    return app


app = create_app()
