// Map body for /app/map (lazy: pulls in react-leaflet). Ward shading by report count, complaints as filled dots and
// feed posts as rings, both colored by department. Tapping a marker opens the complaint or post.
import { useMemo } from 'react';
import { CircleMarker, GeoJSON, Tooltip } from 'react-leaflet';
import type { Feature, FeatureCollection } from 'geojson';
import type { Layer, PathOptions } from 'leaflet';
import { useTranslation } from 'react-i18next';
import { HYDERABAD, MapView } from '@/design/components';
import type { WardsGeoJSON } from '@/lib/api/endpoints';
import type { CivicMapItem, CivicMapWard } from '@/lib/api/civic';
import { pickLocalized } from '@/lib/localized';
import { DEPARTMENT_IDS } from './nearbyGeo';

/** SVG attributes can't use var(), so colors go through classes (see NearbyMap). */
const CSS =
  DEPARTMENT_IDS.map(
    (d) =>
      `.jv-c-${d}{stroke:var(--surface)!important;fill:var(--dept-${d})!important}` +
      `.jv-p-${d}{stroke:var(--dept-${d})!important;fill:var(--surface)!important}`,
  ).join('') + '.jv-ward{stroke:var(--danger)!important;fill:var(--danger)!important}';

function wardOpacity(count: number, max: number): number {
  if (!max || !count) return 0.03;
  return 0.08 + 0.47 * (count / max);
}

export default function CivicMapView({
  items,
  wards,
  geo,
  showWards,
  height,
  ariaLabel,
  onOpen,
}: {
  items: CivicMapItem[];
  wards: CivicMapWard[];
  geo?: WardsGeoJSON;
  showWards: boolean;
  height: number | string;
  ariaLabel: string;
  onOpen: (item: CivicMapItem) => void;
}) {
  const { t, i18n } = useTranslation('citizen');
  const counts = useMemo(() => new Map(wards.map((w) => [w.ward_id, w.count])), [wards]);
  const max = Math.max(0, ...wards.map((w) => w.count));
  const key = wards.map((w) => w.count).join(',');

  const style = (f?: Feature): PathOptions => {
    const id = (f?.properties as { id?: string } | undefined)?.id ?? '';
    return { className: 'jv-ward', weight: 1, opacity: 0.35, fillOpacity: wardOpacity(counts.get(id) ?? 0, max) };
  };
  const onEach = (f: Feature, layer: Layer) => {
    const p = f.properties as { id: string; name: string };
    layer.bindTooltip(t('civicmap.ward_tip', { ward: p.name, count: counts.get(p.id) ?? 0 }), { sticky: true });
  };

  return (
    <>
      <style>{CSS}</style>
      <MapView
        center={HYDERABAD}
        zoom={11}
        height={height}
        scrollWheelZoom={false}
        showBoundaryNote={showWards}
        ariaLabel={ariaLabel}
      >
        {showWards && geo && (
          <GeoJSON
            key={key}
            data={geo as unknown as FeatureCollection}
            style={style}
            onEachFeature={onEach}
          />
        )}
        {items.map((it) => {
          const label =
            it.kind === 'complaint' ? pickLocalized(it.title, i18n.language).text : it.text.slice(0, 80);
          return (
            <CircleMarker
              key={`${it.kind}:${it.id}`}
              center={[it.lat, it.lng]}
              radius={it.kind === 'complaint' ? 7 : 6}
              className={it.kind === 'complaint' ? `jv-c-${it.category}` : `jv-p-${it.category}`}
              pathOptions={{ weight: it.kind === 'complaint' ? 1.5 : 3, fillOpacity: 0.9 }}
              eventHandlers={{ click: () => onOpen(it) }}
            >
              <Tooltip direction="top" offset={[0, -6]}>
                <span className="block max-w-56 truncate text-xs">
                  {it.kind === 'complaint' ? t('civicmap.tip_complaint') : t('civicmap.tip_post')}: {label}
                </span>
              </Tooltip>
            </CircleMarker>
          );
        })}
      </MapView>
    </>
  );
}
