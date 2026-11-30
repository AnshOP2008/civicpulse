import 'leaflet/dist/leaflet.css';
import { useEffect, useRef, useState } from 'react';
import { MapContainer, TileLayer, useMap } from 'react-leaflet';
import { useTranslation } from 'react-i18next';
import { useTheme } from '@/lib/prefs/store';
import { cn } from '@/lib/utils';
import { HYDERABAD, type MapViewProps } from './MapView';

// CARTO basemaps now require an API key (tiles come back watermarked), so the default is keyless
// OpenStreetMap tiles; the Ink theme darkens them with a CSS filter (see `.jv-tiles-dark` below).
// Set VITE_TILE_URL (+ VITE_TILE_ATTRIBUTION) to use another provider, e.g. a keyed CARTO URL.
const TILE_URL =
  (import.meta.env.VITE_TILE_URL as string | undefined) || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const ATTRIBUTION =
  (import.meta.env.VITE_TILE_ATTRIBUTION as string | undefined) ||
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const DARK_FILTER = 'invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9) saturate(0.6)';

/**
 * Zoom by gesture instead of +/- buttons. Touch screens: two-finger pinch (Leaflet touchZoom). Laptops: a trackpad
 * pinch arrives as a wheel event with ctrlKey set, as does Ctrl + mouse wheel; both zoom smoothly around the pointer.
 * A plain scroll keeps scrolling the page (unless the caller opted into wheel zoom) and shows a short hint instead.
 */
function GestureZoom({ wheelZoomsToo, onHint }: { wheelZoomsToo: boolean; onHint: () => void }) {
  const map = useMap();
  useEffect(() => {
    const el = map.getContainer();
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !wheelZoomsToo) {
        onHint();
        return;
      }
      e.preventDefault();
      // Pinch sends many small deltas; a mouse-wheel notch sends one large one. Cap each step at half a zoom level.
      const delta = Math.max(-0.5, Math.min(0.5, -e.deltaY * (e.ctrlKey ? 0.01 : 0.004)));
      const next = Math.min(map.getMaxZoom(), Math.max(map.getMinZoom(), map.getZoom() + delta));
      map.setZoomAround(map.mouseEventToContainerPoint(e as unknown as MouseEvent), next, { animate: false });
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [map, wheelZoomsToo, onHint]);
  return null;
}

export default function MapViewImpl({
  center = HYDERABAD,
  zoom = 12,
  className,
  height,
  children,
  scrollWheelZoom = false,
  showBoundaryNote,
  ariaLabel,
}: MapViewProps) {
  const theme = useTheme();
  const { t } = useTranslation('common');
  const [hint, setHint] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  const showHint = useRef(() => {
    setHint(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setHint(false), 1400);
  }).current;
  const dark = theme === 'ink' && !import.meta.env.VITE_TILE_URL;
  return (
    <div
      className={cn('relative overflow-hidden rounded-[var(--radius-lg)] border', className)}
      style={{ height }}
      role="region"
      aria-label={ariaLabel ?? t('map.label')}
    >
      {dark && <style>{`.jv-tiles-dark .leaflet-tile-pane{filter:${DARK_FILTER}}`}</style>}
      <MapContainer
        center={[center.lat, center.lng]}
        zoom={zoom}
        zoomControl={false}
        scrollWheelZoom={false}
        touchZoom
        doubleClickZoom
        zoomSnap={0}
        zoomDelta={0.5}
        className={cn('size-full', dark && 'jv-tiles-dark')}
        attributionControl
      >
        <GestureZoom wheelZoomsToo={scrollWheelZoom} onHint={showHint} />
        <TileLayer url={TILE_URL} attribution={ATTRIBUTION} maxZoom={19} />
        {children}
      </MapContainer>
      {hint && (
        <span className="pointer-events-none absolute inset-x-0 bottom-8 z-[600] mx-auto w-fit rounded-full bg-black/70 px-3 py-1.5 text-xs text-white">
          {t('map.zoom_hint')}
        </span>
      )}
      {showBoundaryNote && (
        <span className="glass pointer-events-none absolute start-2 top-2 z-[500] rounded-full px-2.5 py-1 text-[11px] font-medium">
          {t('map.approximate_boundaries')}
        </span>
      )}
    </div>
  );
}
