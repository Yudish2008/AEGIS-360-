import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type {
  AccuracyEvaluationRecord,
  GeoreferencedDetectionRecord,
  MissionGeographicContext,
} from "../../../../packages/contracts/index.ts";

interface PostMissionMapProps {
  records: GeoreferencedDetectionRecord[];
  evaluation: AccuracyEvaluationRecord | null;
  context?: MissionGeographicContext | null;
  selectedDetectionId: string | null;
  onSelectDetection: (detectionId: string) => void;
}

const LABEL_COLORS: Record<string, string> = {
  person: "#34d399",
  vehicle: "#38bdf8",
  building: "#fbbf24",
  flooded_area: "#60a5fa",
  damage_indicator: "#f87171",
  other: "#cbd5e1",
};

const WIDTH = 680;
const HEIGHT = 360;
const PAD = 44;

export function PostMissionMap({
  records,
  evaluation,
  context,
  selectedDetectionId,
  onSelectDetection,
}: PostMissionMapProps) {
  const [mapMode, setMapMode] = useState<"satellite" | "street" | "offline_grid">("satellite");
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const leafletMapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const tileLayerRef = useRef<L.TileLayer | null>(null);

  const located = records.filter((r) => r.location !== null);
  const gtPoints = evaluation?.matches ?? [];

  // Initialize Leaflet map once when interactive mode is active and coordinates exist
  useEffect(() => {
    if (mapMode === "offline_grid" || located.length === 0) {
      if (leafletMapRef.current) {
        leafletMapRef.current.remove();
        leafletMapRef.current = null;
        layerGroupRef.current = null;
        tileLayerRef.current = null;
      }
      return;
    }

    if (!mapContainerRef.current) return;

    if (!leafletMapRef.current) {
      const first = located[0].location!;
      const map = L.map(mapContainerRef.current, {
        center: [first.lat, first.lon],
        zoom: 17,
        zoomControl: true,
      });
      L.control.scale({ imperial: false, metric: true }).addTo(map);
      leafletMapRef.current = map;
      layerGroupRef.current = L.layerGroup().addTo(map);
    }

    const map = leafletMapRef.current;
    if (tileLayerRef.current) {
      map.removeLayer(tileLayerRef.current);
    }

    if (mapMode === "satellite") {
      tileLayerRef.current = L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        {
          attribution: "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics",
          maxZoom: 20,
        }
      ).addTo(map);
    } else {
      tileLayerRef.current = L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
          attribution: "&copy; OpenStreetMap contributors",
          maxZoom: 19,
        }
      ).addTo(map);
    }
  }, [mapMode, located.length]);

  // Update markers, uncertainty circles, context overlays, and ground truth pins
  useEffect(() => {
    const map = leafletMapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group || mapMode === "offline_grid" || located.length === 0) return;

    group.clearLayers();
    const bounds = L.latLngBounds([]);

    for (const rec of located) {
      const lat = rec.location!.lat;
      const lon = rec.location!.lon;
      const color = LABEL_COLORS[rec.label] || LABEL_COLORS.other;
      const isSelected = selectedDetectionId === rec.detection_id;

      if (rec.uncertainty_m && rec.uncertainty_m > 0) {
        L.circle([lat, lon], {
          radius: rec.uncertainty_m,
          color,
          weight: 1.5,
          dashArray: "4 4",
          fillColor: color,
          fillOpacity: 0.14,
        }).addTo(group);
      }

      const marker = L.circleMarker([lat, lon], {
        radius: isSelected ? 9 : 6,
        color: isSelected ? "#fde047" : "#09101a",
        weight: isSelected ? 3 : 1.5,
        fillColor: color,
        fillOpacity: 0.95,
      }).addTo(group);

      const confText =
        rec.confidence !== null ? `${(rec.confidence * 100).toFixed(0)}%` : rec.method;
      marker.bindPopup(
        `<strong>${rec.label}</strong> (${confText})<br/>` +
          `Coords: ${lat.toFixed(6)}, ${lon.toFixed(6)}<br/>` +
          `Uncertainty: &plusmn;${rec.uncertainty_m ?? "?"} m<br/>` +
          `<small>${rec.projection_notes}</small>`
      );
      marker.on("click", () => onSelectDetection(rec.detection_id));
      bounds.extend([lat, lon]);
    }

    for (const m of gtPoints) {
      L.polyline(
        [
          [m.predicted_lat, m.predicted_lon],
          [m.true_lat, m.true_lon],
        ],
        {
          color: m.within_target_10m ? "#34d399" : "#f87171",
          weight: 2,
          dashArray: "4 4",
        }
      ).addTo(group);

      L.circleMarker([m.true_lat, m.true_lon], {
        radius: 6,
        color: "#111827",
        weight: 2,
        fillColor: "#fde047",
        fillOpacity: 1,
      })
        .bindPopup(
          `<strong>Ground Truth: ${m.label}</strong><br/>` +
            `Error: ${m.error_m.toFixed(2)} m (${m.within_target_10m ? "<= 10m MET" : "> 10m"})`
        )
        .addTo(group);
      bounds.extend([m.true_lat, m.true_lon]);
    }

    if (context) {
      for (const fac of context.facilities) {
        L.circleMarker([fac.lat, fac.lon], {
          radius: 6,
          color: "#ffffff",
          weight: 2,
          fillColor: "#a855f7",
          fillOpacity: 0.9,
        })
          .bindPopup(
            `<strong>Facility: ${fac.name}</strong><br/>Type: ${fac.facility_type} (cap ${fac.capacity})`
          )
          .addTo(group);
        bounds.extend([fac.lat, fac.lon]);
      }
      for (const res of context.resources) {
        L.circleMarker([res.lat, res.lon], {
          radius: 5,
          color: "#ffffff",
          weight: 1.5,
          fillColor: "#f97316",
          fillOpacity: 0.9,
        })
          .bindPopup(
            `<strong>Resource: ${res.name}</strong><br/>${res.resource_type} x${res.quantity} (${res.availability})`
          )
          .addTo(group);
        bounds.extend([res.lat, res.lon]);
      }
    }

    if (bounds.isValid()) {
      map.fitBounds(bounds.pad(0.25), { maxZoom: 18 });
    }
  }, [located, gtPoints, context, selectedDetectionId, mapMode, onSelectDetection]);

  useEffect(() => {
    return () => {
      if (leafletMapRef.current) {
        leafletMapRef.current.remove();
        leafletMapRef.current = null;
      }
    };
  }, []);

  if (located.length === 0) {
    return (
      <div className="notice" role="status">
        No georeferenced coordinates are available for this mission yet. Upload media with
        GNSS latitude, longitude, positive altitude (AGL), and focal length calibration,
        then run analysis.
      </div>
    );
  }

  // Offline SVG computation
  const allLats = [
    ...located.map((r) => r.location!.lat),
    ...gtPoints.map((g) => g.true_lat),
  ];
  const allLons = [
    ...located.map((r) => r.location!.lon),
    ...gtPoints.map((g) => g.true_lon),
  ];
  const minLat = Math.min(...allLats);
  const maxLat = Math.max(...allLats);
  const minLon = Math.min(...allLons);
  const maxLon = Math.max(...allLons);
  const midLatRad = (((minLat + maxLat) / 2) * Math.PI) / 180;
  const metersPerDegLat = 111_320;
  const metersPerDegLon = Math.max(10_000, 111_320 * Math.cos(midLatRad));
  const rawSpanNorthM = Math.max(40, (maxLat - minLat) * metersPerDegLat);
  const rawSpanEastM = Math.max(40, (maxLon - minLon) * metersPerDegLon);
  const spanM = Math.max(rawSpanNorthM, rawSpanEastM) * 1.25;
  const centerLat = (minLat + maxLat) / 2;
  const centerLon = (minLon + maxLon) / 2;
  const plotW = WIDTH - PAD * 2;
  const plotH = HEIGHT - PAD * 2;
  const pxPerMeter = Math.min(plotW, plotH) / spanM;

  function toSvg(lat: number, lon: number): { x: number; y: number } {
    const eastM = (lon - centerLon) * metersPerDegLon;
    const northM = (lat - centerLat) * metersPerDegLat;
    return {
      x: WIDTH / 2 + eastM * pxPerMeter,
      y: HEIGHT / 2 - northM * pxPerMeter,
    };
  }

  const scaleMeters = spanM > 400 ? 100 : spanM > 120 ? 50 : 10;
  const scalePx = scaleMeters * pxPerMeter;

  return (
    <div className="map-wrapper">
      <div className="action-row" role="group" aria-label="Map layer switcher">
        <button
          type="button"
          className={mapMode === "satellite" ? "btn-primary" : "btn-secondary"}
          onClick={() => setMapMode("satellite")}
        >
          Satellite Map
        </button>
        <button
          type="button"
          className={mapMode === "street" ? "btn-primary" : "btn-secondary"}
          onClick={() => setMapMode("street")}
        >
          Street Map
        </button>
        <button
          type="button"
          className={mapMode === "offline_grid" ? "btn-primary" : "btn-secondary"}
          onClick={() => setMapMode("offline_grid")}
        >
          Offline Grid
        </button>
      </div>

      {mapMode !== "offline_grid" ? (
        <div
          ref={mapContainerRef}
          className="leaflet-map-box"
          role="region"
          aria-label={`Interactive ${mapMode} map showing ${located.length} georeferenced detections`}
        />
      ) : (
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className="geo-map-svg"
          role="img"
          aria-label={`Offline coordinate map showing ${located.length} georeferenced detections`}
        >
          <rect x={0} y={0} width={WIDTH} height={HEIGHT} fill="#09101a" rx={8} />
          {[0.25, 0.5, 0.75].map((frac) => (
            <g key={frac}>
              <line
                x1={PAD}
                y1={PAD + plotH * frac}
                x2={WIDTH - PAD}
                y2={PAD + plotH * frac}
                stroke="#1e2d44"
                strokeDasharray="4 4"
              />
              <line
                x1={PAD + plotW * frac}
                y1={PAD}
                x2={PAD + plotW * frac}
                y2={HEIGHT - PAD}
                stroke="#1e2d44"
                strokeDasharray="4 4"
              />
            </g>
          ))}
          {gtPoints.map((m) => {
            const pred = toSvg(m.predicted_lat, m.predicted_lon);
            const gt = toSvg(m.true_lat, m.true_lon);
            return (
              <g key={`gt-${m.detection_id}-${m.label}`}>
                <line
                  x1={pred.x}
                  y1={pred.y}
                  x2={gt.x}
                  y2={gt.y}
                  stroke={m.within_target_10m ? "#34d399" : "#f87171"}
                  strokeWidth={1.75}
                  strokeDasharray="3 3"
                />
                <polygon
                  points={`${gt.x},${gt.y - 6} ${gt.x + 6},${gt.y + 5} ${gt.x - 6},${gt.y + 5}`}
                  fill="#fde047"
                  stroke="#111827"
                  strokeWidth={1.2}
                />
              </g>
            );
          })}
          {located.map((rec) => {
            const pos = toSvg(rec.location!.lat, rec.location!.lon);
            const color = LABEL_COLORS[rec.label] || LABEL_COLORS.other;
            const radiusPx = rec.uncertainty_m
              ? Math.max(6, Math.min(80, rec.uncertainty_m * pxPerMeter))
              : 8;
            const isSelected = selectedDetectionId === rec.detection_id;
            return (
              <g
                key={rec.detection_id}
                tabIndex={0}
                role="button"
                aria-label={`${rec.label} at ${rec.location!.lat.toFixed(5)}, ${rec.location!.lon.toFixed(5)}`}
                onClick={() => onSelectDetection(rec.detection_id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectDetection(rec.detection_id);
                  }
                }}
                style={{ cursor: "pointer" }}
              >
                <circle
                  cx={pos.x}
                  cy={pos.y}
                  r={radiusPx}
                  fill={color}
                  fillOpacity={0.14}
                  stroke={color}
                  strokeOpacity={0.6}
                  strokeDasharray="4 3"
                />
                <circle
                  cx={pos.x}
                  cy={pos.y}
                  r={isSelected ? 7 : 5}
                  fill={color}
                  stroke={isSelected ? "#fde047" : "#09101a"}
                  strokeWidth={isSelected ? 2.5 : 1.5}
                />
              </g>
            );
          })}
          <text x={WIDTH - 34} y={28} fill="#b1c0d8" fontSize={12} fontWeight={700}>
            N ↑
          </text>
          <line
            x1={PAD}
            y1={HEIGHT - 18}
            x2={PAD + scalePx}
            y2={HEIGHT - 18}
            stroke="#eef3fb"
            strokeWidth={2}
          />
          <text x={PAD} y={HEIGHT - 24} fill="#eef3fb" fontSize={11}>
            {scaleMeters} m
          </text>
        </svg>
      )}

      <div className="map-legend">
        <span>
          <strong style={{ color: "#34d399" }}>●</strong> Person
        </span>
        <span>
          <strong style={{ color: "#38bdf8" }}>●</strong> Vehicle
        </span>
        <span>
          <strong style={{ color: "#fbbf24" }}>●</strong> Building
        </span>
        <span>
          <strong style={{ color: "#60a5fa" }}>●</strong> Flooded Area
        </span>
        <span>
          <strong style={{ color: "#a855f7" }}>●</strong> Facility
        </span>
        <span>
          <strong style={{ color: "#f97316" }}>●</strong> Resource
        </span>
        <span>
          <strong style={{ color: "#fde047" }}>▲</strong> Ground Truth
        </span>
        <span className="muted">Dashed circle = positional uncertainty (m)</span>
      </div>
    </div>
  );
}
