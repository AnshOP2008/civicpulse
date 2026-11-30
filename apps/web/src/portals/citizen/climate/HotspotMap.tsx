// Leaflet layer for the waterlogging risk index (lazy-loaded with the map).
import { CircleMarker, Tooltip } from 'react-leaflet';
import { useTranslation } from 'react-i18next';
import type { WaterloggingLocality } from '@contracts/types';
import { MapView } from '@/design/components';

const STYLE =
  '.jv-wl-high{stroke:var(--danger)!important;fill:var(--danger)!important}' +
  '.jv-wl-medium{stroke:var(--warning)!important;fill:var(--warning)!important}' +
  '.jv-wl-low{stroke:var(--success)!important;fill:var(--success)!important}';
const RADIUS = { high: 13, medium: 10, low: 7 };

export default function HotspotMap({ spots }: { spots: WaterloggingLocality[] }) {
  const { t } = useTranslation('citizen');
  return (
    <>
      <style>{STYLE}</style>
      <MapView height={340} zoom={11} ariaLabel={t('climate.hz_map_label')}>
        {spots.map((s) => (
          <CircleMarker
            key={s.id}
            center={[s.lat, s.lng]}
            radius={RADIUS[s.level]}
            className={`jv-wl-${s.level}`}
            pathOptions={{ weight: 2, fillOpacity: 0.45 }}
          >
            <Tooltip>
              <strong>{s.name}</strong> · {t(`climate.hz_level_${s.level}`)} · {s.score.toFixed(2)}
            </Tooltip>
          </CircleMarker>
        ))}
      </MapView>
    </>
  );
}
