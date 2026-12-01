"""Conservative CAP geometry context; never interprets absence as an all-clear."""
from copy import deepcopy
from datetime import datetime, UTC
import math


def pair(raw):
    parts = raw.split(',')
    if len(parts) != 2:
        raise ValueError('Expected latitude,longitude')
    lat, lon = map(float, parts)
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError('Invalid coordinate')
    return lat, lon


def polygon_contains(raw, lat, lon):
    points = [pair(value) for value in raw.split()]
    if not 4 <= len(points) <= 512 or points[0] != points[-1] or len(set(points[:-1])) != len(points)-1:
        raise ValueError('Polygon must be closed and bounded')
    if max(p[1] for p in points)-min(p[1] for p in points) > 180:
        raise ValueError('Dateline geometry requires separate handling')
    if abs(sum(a[1]*b[0]-b[1]*a[0] for a,b in zip(points,points[1:], strict=False))) < 1e-12:
        raise ValueError('Degenerate polygon')
    def cross(a,b,c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def intersects(a,b,c,d):
        if any(max(min(a[k],b[k]),min(c[k],d[k])) > min(max(a[k],b[k]),max(c[k],d[k]))+1e-12 for k in (0,1)):
            return False
        return cross(a,b,c)*cross(a,b,d) <= 1e-12 and cross(c,d,a)*cross(c,d,b) <= 1e-12
    edges = list(zip(points,points[1:], strict=False))
    for i,(a,b) in enumerate(edges):
        for j in range(i+2,len(edges)):
            if i==0 and j==len(edges)-1:
                continue
            if intersects(a,b,*edges[j]):
                raise ValueError('Non-simple polygon')
    inside = False
    for (y1,x1),(y2,x2) in zip(points,points[1:], strict=False):
        side = (lon-x1)*(y2-y1)-(lat-y1)*(x2-x1)
        if abs(side) <= 1e-10 and min(x1,x2)-1e-10 <= lon <= max(x1,x2)+1e-10 and min(y1,y2)-1e-10 <= lat <= max(y1,y2)+1e-10:
            return True
        if (y1 > lat) != (y2 > lat) and lon < (x2-x1)*(lat-y1)/(y2-y1)+x1:
            inside = not inside
    return inside


def circle_contains(raw, lat, lon):
    values = raw.split()
    if len(values) != 2:
        raise ValueError('Expected CAP center and radius')
    y,x = pair(values[0])
    radius = float(values[1])
    if not math.isfinite(radius) or not 0 <= radius <= 20040:
        raise ValueError('Invalid radius in km')
    dy, dx = math.radians(lat-y), math.radians(lon-x)
    a = math.sin(dy/2)**2+math.cos(math.radians(y))*math.cos(math.radians(lat))*math.sin(dx/2)**2
    distance = 6371.0088*2*math.asin(math.sqrt(min(1,max(0,a))))
    return distance <= radius+1e-7


def location_match(areas, lat, lon):
    try:
        lat,lon = pair(f'{lat},{lon}')
    except (ValueError,TypeError):
        return 'cannot-determine'
    valid = invalid = 0
    for area in areas:
        for field, check in [('polygons',polygon_contains),('circles',circle_contains)]:
            for raw in area.get(field,[]):
                try:
                    hit = check(raw,lat,lon)
                    valid += 1
                    if hit:
                        return 'inside-published-geometry'
                except (ValueError,TypeError,OverflowError):
                    invalid += 1
    return 'outside-published-geometry' if valid and not invalid else 'cannot-determine'


def annotate(report, lat=None, lon=None, now=None):
    from .official_alerts import _time
    now = now or datetime.now(UTC)
    result = deepcopy(report)
    rows = result.get('alerts',[])
    for row in rows:
        end, start = _time(row.get('expires_at')), _time(row.get('effective_at'))
        row['validity'] = ('cancelled' if row.get('message_type') == 'Cancel' else 'expired' if end and end <= now else 'not-yet-effective' if start and start > now else 'within-validity-period' if end and start else 'validity-unknown')
        row['location_match'] = location_match(row.get('area_geometry',[]),lat,lon) if lat is not None and lon is not None else 'location-not-selected'
        row['superseded_by'] = []
        for other in rows:
            sent, original = _time(other.get('issued_at')), _time(row.get('issued_at'))
            if other is row or other.get('message_type') not in {'Update','Cancel'} or not sent or not original or sent < original:
                continue
            for reference in other.get('references','').split():
                fields = reference.split(',')
                if len(fields)==3 and fields == [row.get('agency'),row.get('id'),row.get('issued_at')]:
                    if other.get('id') not in row['superseded_by']:
                        row['superseded_by'].append(other.get('id'))
    result['assessed_at'] = now.isoformat(timespec='seconds')
    result['coverage'] = 'Bounded national preview; all sampled messages retained. Selected point compared only with supported published geometry, not exhaustive local warning coverage.'
    result['location_context'] = {'selected':lat is not None and lon is not None,
        'method':'CAP published polygons/circles only; area names/geocodes are not geocoded. Regional planar polygon approximation, boundaries included; dateline-spanning/invalid geometry is unknown.',
        'notice':'Only this bounded national feed sample is checked. Outside geometry, missing geometry, superseded messages or no matches never mean safe conditions or an all-clear.'}
    return result
