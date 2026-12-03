"""Privacy-aware public charge evidence. No raw coordinates in the projection."""
from datetime import datetime
from hashlib import sha256
from math import asin, cos, isfinite, radians, sin, sqrt
import json


def finite(value):
    try:
        v=float(value)
        return v if isfinite(v) else None
    except (TypeError, ValueError, OverflowError):
        return None


def coords(position):
    if not isinstance(position,dict):
        return None
    geometry=position.get("geometry",position)
    if not isinstance(geometry,dict):
        return None
    pair=geometry.get("coordinates")
    if not isinstance(pair,(list,tuple)) or len(pair)<2:
        return None
    lon,lat=map(finite,pair[:2])
    if lat is None or lon is None or not -90<=lat<=90 or not -180<=lon<=180:
        return None
    return lat,lon


def distance_m(a,b):
    lat1,lon1,lat2,lon2=map(radians,(*a,*b))
    x=sin((lat2-lat1)/2)**2+cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
    return 12742000*asin(sqrt(min(1,max(0,x))))


def valid_time(value):
    if not isinstance(value,str):
        return None
    try:
        t=datetime.fromisoformat(value.replace("Z","+00:00"))
        return t.isoformat() if t.tzinfo else None
    except (ValueError,TypeError):
        return None


def session_evidence(charge,zones):
    """Project archived location to today's configured HA zones as a hint only.
    Old entries do not have a fix timestamp; never substitute charging time.
    Canonical keys can change during reconciliation; source keys are opaque
    stable identifiers for retained source observations, not visit IDs.
    """
    loc=charge.get("location")
    pos=coords(loc)
    hits=[]
    if pos is not None:
        for z in zones:
            if not isinstance(z,dict) or not isinstance(z.get("entity_id"),str) or not z["entity_id"].startswith("zone."):
                continue
            lat,lon,radius=(finite(z.get(k)) for k in ("latitude","longitude","radius"))
            if lat is None or lon is None or radius is None or radius<=0 or not -90<=lat<=90 or not -180<=lon<=180:
                continue
            if distance_m(pos,(lat,lon))<=radius:
                hits.append(z["entity_id"])
    source=charge.get("location_source")
    if source not in ("live_tracker","next_trip_start","ha_recorder","server_trip","recorder","tracker_archive"):
        source=None
    observed_at=valid_time(loc.get("observed_at")) if pos is not None and isinstance(loc,dict) and loc.get("timestamp_kind")=="ha_state_update" else None
    accuracy=finite(loc.get("accuracy_m")) if pos is not None and isinstance(loc,dict) else None
    raw_id=charge.get("raw_live_id")
    prev,nxt=charge.get("previous_trip_id"),charge.get("next_trip_id")
    key_parts=["observed",str(raw_id)] if raw_id is not None and str(raw_id) else ["parking",str(prev),str(nxt)] if prev and nxt and charge.get("quality")=="reconstructed" else None
    key=sha256(json.dumps(key_parts,separators=(",",":")).encode()).hexdigest() if key_parts else None
    start_mileage=finite(charge.get("start_mileage_km"))
    parking_mileage=finite(charge.get("parking_mileage_km"))
    return {"schema":1,"canonical_id":charge.get("id"),"source_key":key,
            "start_mileage_km":start_mileage if start_mileage is not None and start_mileage>=0 else None,
            "parking_mileage_km":parking_mileage if parking_mileage is not None and parking_mileage>=0 else None,
            "location":{"zone_entity_ids":sorted(set(hits)),"source":source,
                        "observed_at":observed_at,"timestamp_kind":"ha_state_update" if observed_at else None,
                        "accuracy_m":accuracy if accuracy is not None and accuracy>=0 else None,
                        "zone_evaluation":"current_geofences","quality":"hint" if pos is not None else "unavailable"}}
