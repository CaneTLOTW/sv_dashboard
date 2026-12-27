import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../custom_components/sv_dashboard/static/charge-history-core.js", import.meta.url), "utf8");
const {
    buildChargeSessions,
    buildLocalChargeSessions,
    findChargeSession,
    mergeChargeSessions,
    storedSocHistoryStates,
    validateChargingSocTimeline,
} = await import(`data:text/javascript,${encodeURIComponent(source)}`);

test("stored SOC curve prefers HA observation time over frozen source time", () => {
    const rows = storedSocHistoryStates([
        {
            soc: 62,
            source_time: "2026-09-16T15:34:34Z",
            received_at: "2026-10-02T14:59:00Z",
        },
        {
            soc: 65,
            source_time: "2026-09-16T15:34:34Z",
            received_at: "2026-10-02T15:27:00Z",
        },
        {
            soc: 70,
            source_time: "2026-09-16T15:34:34Z",
            received_at: "2026-10-02T17:02:00Z",
        },
    ]);

    assert.deepEqual(
        rows.map((row) => row.last_updated),
        [
            "2026-10-02T14:59:00Z",
            "2026-10-02T15:27:00Z",
            "2026-10-02T17:02:00Z",
        ],
    );
    assert.deepEqual(rows.map((row) => row.state), [62, 65, 70]);
});

const state = (value, timestamp, attributes = undefined) => ({
    state: String(value),
    last_changed: timestamp,
    ...(attributes ? { attributes } : {}),
});

const rawSessions = buildChargeSessions({
    chargingStates: [
        state("on", "2026-08-14T08:00:00Z"),
        state("off", "2026-08-14T09:00:00Z"),
        state("on", "2026-08-14T12:00:00Z"),
        state("off", "2026-08-14T13:00:00Z"),
    ],
    socStates: [
        state(20, "2026-08-14T08:00:00Z"),
        state(40, "2026-08-14T09:00:00Z"),
        state(50, "2026-08-14T12:00:00Z"),
        state(80, "2026-08-14T13:00:00Z"),
    ],
    modeStates: [state("AC", "2026-08-14T07:59:00Z")],
});

const localOnly = buildLocalChargeSessions([
    state("unknown", "2026-08-14T14:00:00Z", {
        start_time: "2026-08-14T10:00:00Z",
        end_time: "2026-08-14T11:30:00Z",
        duration_seconds: 5400,
        soc_start: 35,
        soc_end: 65,
        capacity_kwh: 43.4,
        energy_kwh: 13.02,
        average_power_kw: 8.68,
        charge_type: "AC",
    }),
]);

assert.equal(localOnly.length, 1, "historical local result must be usable while current state is unknown");
assert.match(localOnly[0].id, /^charge-2026-08-14T10:00:00\.000Z$/);

const matchingLocal = buildLocalChargeSessions([
    state("unknown", "2026-08-14T14:00:00Z", {
        start_time: "2026-08-14T08:02:00Z",
        end_time: "2026-08-14T09:00:00Z",
        duration_seconds: 3480,
        soc_start: 20,
        soc_end: 40,
        capacity_kwh: 43.4,
        energy_kwh: 8.68,
        average_power_kw: 8.97,
        charge_type: "AC",
    }),
]);

const merged = mergeChargeSessions(rawSessions, matchingLocal);
assert.equal(merged.length, 2, "matching local and recorder sessions must be deduplicated");
const matched = merged.find((session) => session.id === matchingLocal[0].id);
assert.equal(matched?.id, matchingLocal[0].id, "local replacement must keep one stable session ID");
assert.equal(findChargeSession(merged, matchingLocal[0].id)?.id, matchingLocal[0].id);
assert.equal(findChargeSession(merged, matchingLocal[0].start)?.id, matchingLocal[0].id, "old timestamp selections remain compatible");

const localMerged = mergeChargeSessions([], localOnly);
assert.equal(localMerged.length, 1, "a recorder-only local result must be selectable");
assert.equal(findChargeSession(localMerged, localOnly[0].id)?.id, localOnly[0].id);

assert.equal(matched?.start, "2026-08-14T08:02:00Z");
assert.equal(mergeChargeSessions(rawSessions, []).at(0).start, "2026-08-14T12:00:00.000Z", "without a selection the newest session is first");
assert.equal(findChargeSession(merged, "charge-does-not-exist"), null, "unknown selections must not silently resolve to another session");

const anomalousSoc = [
    state(67, "2026-09-10T07:59:00Z"),
    state(0, "2026-09-10T08:01:00Z"),
    state(68, "2026-09-10T08:05:00Z"),
    state(80, "2026-09-10T08:30:00Z"),
    state(99, "2026-09-10T09:00:00Z"),
];
const validated = validateChargingSocTimeline(
    anomalousSoc,
    Date.parse("2026-09-10T08:00:00Z"),
    Date.parse("2026-09-10T09:00:00Z"),
);
assert.deepEqual(validated.states.map((item) => Number(item.state)), [67, 68, 80, 99]);
assert.equal(validated.rejected.length, 1);
assert.deepEqual(validated.quality_flags, ["soc_outlier_rejected"]);

const anomalySession = buildChargeSessions({
    chargingStates: [
        state("off", "2026-09-10T07:59:00Z"),
        state("on", "2026-09-10T08:00:00Z"),
        state("off", "2026-09-10T09:00:00Z"),
    ],
    socStates: anomalousSoc,
    fallbackCapacity: 42.2,
});
assert.equal(anomalySession.length, 1);
assert.equal(anomalySession[0].soc_start, 67, "transient 0 % must not replace the real charging baseline");
assert.equal(anomalySession[0].soc_end, 99);
assert.equal(anomalySession[0].rejected_soc_samples, 1);
assert.deepEqual(anomalySession[0].quality_flags, ["soc_outlier_rejected"]);
assert.ok(Math.abs(anomalySession[0].energy_kwh - 13.504) < 0.001, "energy must use the validated 67 -> 99 % delta");


const richRecorder = [{
    id: "charge-2026-10-02T14:59:00.000Z",
    start: "2026-10-02T14:59:00Z",
    end: "2026-10-02T17:02:00Z",
    duration_seconds: 7380,
    soc_start: 62,
    soc_end: 70,
    capacity_kwh: 42,
    energy_kwh: 3.36,
    average_power_kw: 1.64,
    maximum_power_kw: null,
    charge_type: "AC",
}];
const sparseLocal = buildLocalChargeSessions([
    state("unknown", "2026-10-02T17:03:00Z", {
        start_time: "2026-10-02T14:59:00Z",
        end_time: "2026-10-02T17:02:00Z",
        duration_seconds: 7380,
        soc_start: null,
        soc_end: 70,
        capacity_kwh: 42,
        energy_kwh: null,
        average_power_kw: null,
        maximum_power_kw: null,
        charge_type: "Unknown",
    }),
]);
const enriched = mergeChargeSessions(richRecorder, sparseLocal);
assert.equal(enriched.length, 1, "sparse local and rich recorder evidence must remain one session");
assert.equal(enriched[0].soc_start, 62, "known recorder start SOC must enrich missing local summary");
assert.equal(enriched[0].energy_kwh, 3.36, "known recorder energy must survive sparse local merge");
assert.equal(enriched[0].average_power_kw, 1.64);
assert.equal(enriched[0].charge_type, "AC");

const dsIntermediate = [{
    id: "charge-2026-10-02T19:54:00.000Z",
    start: "2026-10-02T19:54:00Z",
    end: "2026-10-03T01:35:00Z",
    duration_seconds: 20460,
    soc_start: 24,
    soc_end: 96,
    capacity_kwh: 14.6,
    energy_kwh: 10.51,
    average_power_kw: 1.85,
    maximum_power_kw: 1.5,
    maximum_power_kw_estimated: true,
    charge_type: "AC",
}];
const dsFinished = buildLocalChargeSessions([
    state("unknown", "2026-10-03T01:37:00Z", {
        start_time: "2026-10-02T19:54:00Z",
        end_time: "2026-10-03T01:36:00Z",
        duration_seconds: 20520,
        soc_start: 24,
        soc_end: 99,
        capacity_kwh: 14.6,
        energy_kwh: 10.95,
        average_power_kw: 1.92,
        maximum_power_kw: 1.5,
        maximum_power_kw_estimated: true,
        charge_type: "slow",
    }),
]);
const dsMerged = mergeChargeSessions(dsIntermediate, dsFinished);
assert.equal(dsMerged.length, 1, "24→96 and later 24→99 evidence must identify one physical charge");
assert.equal(dsMerged[0].soc_end, 99, "later preferred completed boundary must remain authoritative");
assert.equal(dsMerged[0].energy_kwh, 10.95);
assert.equal(dsMerged[0].charge_type, "AC");
assert.equal(dsMerged[0].maximum_power_kw, null, "estimated maximum below average must be suppressed");
assert.ok(dsMerged[0].quality_flags.includes("estimated_max_below_average_suppressed"));

const dsLaterRaw = [{
    id: "charge-2026-10-02T19:54:00.000Z",
    start: "2026-10-02T19:54:00Z",
    end: "2026-10-03T01:36:00Z",
    duration_seconds: 20520,
    soc_start: 24,
    soc_end: 99,
    capacity_kwh: 14.6,
    energy_kwh: 10.95,
    average_power_kw: 1.92,
    maximum_power_kw: null,
    charge_type: "AC",
}];
const dsEarlyLocal = buildLocalChargeSessions([
    state("unknown", "2026-10-03T01:35:30Z", {
        start_time: "2026-10-02T19:54:00Z",
        end_time: "2026-10-03T01:35:00Z",
        duration_seconds: 20460,
        soc_start: 24,
        soc_end: 96,
        capacity_kwh: 14.6,
        energy_kwh: 10.51,
        average_power_kw: 1.85,
        charge_type: "AC",
    }),
]);
const dsLaterWins = mergeChargeSessions(dsLaterRaw, dsEarlyLocal);
assert.equal(dsLaterWins.length, 1);
assert.equal(dsLaterWins[0].soc_end, 99, "later completed boundary must enrich an earlier local summary");
assert.equal(dsLaterWins[0].energy_kwh, 10.95);
assert.equal(dsLaterWins[0].average_power_kw, 1.92);

const distinctLocal = buildLocalChargeSessions([
    state("unknown", "2026-10-03T09:30:00Z", {
        start_time: "2026-10-03T08:01:00Z",
        end_time: "2026-10-03T09:20:00Z",
        duration_seconds: 4740,
        soc_start: 40,
        soc_end: 60,
        energy_kwh: 5,
        average_power_kw: 3.8,
        charge_type: "AC",
    }),
]);
const nearbyButDistinct = [{
    id: "charge-2026-10-03T08:00:00.000Z",
    start: "2026-10-03T08:00:00Z",
    end: "2026-10-03T09:00:00Z",
    duration_seconds: 3600,
    soc_start: 20,
    soc_end: 40,
    energy_kwh: 5,
    average_power_kw: 5,
    charge_type: "AC",
}];
assert.equal(
    mergeChargeSessions(nearbyButDistinct, distinctLocal).length,
    2,
    "nearby starts with materially different end boundaries must remain separate sessions",
);

console.log("charge-history-core tests passed");

test("confirmed continuous plug groups separate segments without changing curves or summing pause time", async () => {
  const { groupPluggedChargeSessions } = await import(`data:text/javascript,${encodeURIComponent(source)}`);
  const row = (id,start,end,energy,type="AC") => ({id,start:"2026-01-01T"+start+"Z",end:"2026-01-01T"+end+"Z",duration_seconds:(Date.parse("2026-01-01T"+end+"Z")-Date.parse("2026-01-01T"+start+"Z"))/1000,energy_kwh:energy,charge_type:type,quality:"observed",has_charge_curve:true});
  const a=row("a","10:00:00","10:30:00",2), b=row("b","12:00:00","12:30:00",3);
  const window={start:"2026-01-01T09:00:00Z",end:"2026-01-01T13:00:00Z",start_confirmed:true,end_confirmed:true};
  const grouped=groupPluggedChargeSessions([a,b],[window]);
  assert.equal(grouped.length,1);
  assert.equal(grouped[0].energy_kwh,5);
  assert.equal(grouped[0].duration_seconds,3600);
  assert.equal(grouped[0].pause_seconds,5400);
  assert.equal(grouped[0].plug_duration_seconds,14400);
  assert.deepEqual(grouped[0].segments,[a,b]);
  assert.equal(groupPluggedChargeSessions([a,b],[]).length,2);
  assert.equal(groupPluggedChargeSessions([a,{...b,charge_type:"DC"}],[window]).length,2);
  assert.equal(groupPluggedChargeSessions([a,{...b,start:"2026-01-01T10:20:00Z"}],[window]).length,2);
});


test("DC comparison smooths five SOC points and interpolates shared coverage without extrapolation",async()=>{
    const {smoothedSocPower,socWindowSeconds}=await import("../custom_components/sv_dashboard/static/charge-history-core.js");
    const start=Date.parse("2025-01-01T00:00:00Z");
    const samples=[20,23,27,31,36,41,46,50,54,57,60].map((soc,i)=>({soc,received_at:new Date(start+i*120000).toISOString()}));
    const expected=[[23.5,42],[27,48],[31.5,54],[33.5,60],[38.5,60],[43.5,60],[50,48],[53.5,42],[57,36]];
    const actual=smoothedSocPower([...samples].reverse(),40);
    assert.deepEqual(actual.map(p=>[p.soc,Math.round(p.power_kw*10)/10]),expected);
    assert.equal(socWindowSeconds(samples,25,55),820);
    assert.equal(socWindowSeconds(samples,20,60),1200);
    assert.equal(socWindowSeconds(samples,10,50),null);
    assert.equal(socWindowSeconds(samples,25,65),null);
    assert.deepEqual(smoothedSocPower(samples,null),[]);
    assert.deepEqual(smoothedSocPower(samples.slice(0,2),40),[]);
    const invalid=[...samples,{received_at:new Date(start+300000).toISOString(),soc:0}];
    assert.deepEqual(smoothedSocPower(invalid,40),smoothedSocPower(samples,40));
});


test("DC comparison requires observed session capacity and genuine shared SOC coverage",async()=>{
    const {dcComparisonSeries,commonSocWindow,comparisonPowerAtSoc}=await import("../custom_components/sv_dashboard/static/charge-history-core.js");
    const start=Date.parse("2025-01-01T00:00:00Z");
    const sample=(soc,i)=>({soc,received_at:new Date(start+i*120000).toISOString()});
    const make=values=>({id:"synthetic",start:new Date(start).toISOString(),end:new Date(start+120000*(values.length-1)).toISOString(),charge_type:"DC",quality:"observed",comparison_capacity_kwh:40,soc_start:values[0],soc_end:values.at(-1),samples:values.map(sample)});
    const a=make([20,25,30,35,40,45,50,55,60]);
    const b=make([30,35,40,45,50,55,60,65,70]);
    const s=dcComparisonSeries(a),t=dcComparisonSeries(b);
    assert.ok(s&&t);assert.deepEqual(commonSocWindow([s,t]),{from:30,to:60,seconds:[720,720]});
    assert.equal(comparisonPowerAtSoc(s.points,10),null);
    assert.equal(comparisonPowerAtSoc(s.points,40),60);
    assert.equal(dcComparisonSeries({...a,active:true}),null);
    assert.equal(dcComparisonSeries({...a,charge_type:"AC"}),null);
    assert.equal(dcComparisonSeries({...a,quality:"inferred"}),null);
    assert.equal(dcComparisonSeries({...a,comparison_capacity_kwh:null,capacity_kwh:40}),null);
    assert.equal(dcComparisonSeries({...a,samples:[]}),null);
    assert.equal(commonSocWindow([s,dcComparisonSeries(make([65,70,75,80,85]))]),null);
});
