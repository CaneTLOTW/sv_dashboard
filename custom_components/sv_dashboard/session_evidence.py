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


def archived_observation_index(rows):
    """Exact source ID or exact interval key; ambiguous archive keys omitted."""
    result={}
    ambiguous=set()
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict):
            continue
        keys=[]
        if row.get("raw_live_id") is not None:
            keys.append(("raw",str(row["raw_live_id"])))
        if row.get("id") is not None:
            keys.append(("id",str(row["id"])))
        if row.get("start_time") and row.get("end_time"):
            keys.append(("time",str(row["start_time"]),str(row["end_time"])))
        for key in keys:
            if key in result and result[key]!=row:
                ambiguous.add(key)
            result[key]=row
    return {k:v for k,v in result.items() if k not in ambiguous}


def session_evidence_v2(charge,zones,index):
    base=session_evidence(charge,zones)
    base["schema"]=2
    raw=charge.get("raw_live_id")
    original=index.get(("raw",str(raw))) if raw is not None else None
    if original is None:
        original=index.get(("id",str(charge.get("id"))))
    if original is None and charge.get("start_time") and charge.get("end_time"):
        original=index.get(("time",str(charge["start_time"]),str(charge["end_time"])))
    if original and any(original.get(k)!=charge.get(k) for k in ("start_time","end_time")):
        original=None
    observed=original or (charge if charge.get("quality")=="observed" and not charge.get("previous_trip_id") and not charge.get("next_trip_id") else {})
    if not coords(observed.get("location")) and coords(charge.get("observed_location")):
        observed={**observed,"location":charge["observed_location"],"location_source":charge.get("observed_location_source")}
    base["observed_location"]=session_evidence(observed,zones)["location"]
    base["parking_location"]=base["location"] if charge.get("previous_trip_id") and charge.get("next_trip_id") else session_evidence({},zones)["location"]
    base["window_kind"]="parking" if charge.get("previous_trip_id") and charge.get("next_trip_id") else "charge" if charge.get("quality")=="observed" else "unknown"
    base["observed_archive_match"]=bool(original)
    if base["start_mileage_km"] is None:
        base["start_mileage_km"]=session_evidence(observed,zones)["start_mileage_km"]
    return base
