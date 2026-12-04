import assert from "node:assert/strict";
import test from "node:test";
import {historyScopeRows,historyDay,validHistoryRange,historyVisibleCount,nextHistoryCount,boundedHistorySelection} from "../custom_components/sv_dashboard/static/history-scope.js";
const rows=Array.from({length:4000},(_,i)=>({id:String(i),time:new Date(Date.UTC(2026,11,4)-i*86400000).toISOString()}));
const time=row=>row.time;
test("entry limits, not day limits",()=>{for(const kind of ["30","90","180"]){const result=historyScopeRows(rows,{kind},time,"Europe/Berlin");assert.equal(result.length,Number(kind));assert.equal(result.at(-1).id,String(Number(kind)-1));}assert.equal(historyScopeRows(rows.slice(0,12),{kind:"180"},time).length,12);});
test("inclusive multi-year range, HA timezone and DST",()=>{assert.ok(historyScopeRows(rows,{kind:"custom",from:"2018-01-01",to:"2026-12-04"},time,"Europe/Berlin").length>3000-100);assert.equal(historyDay("2025-12-31T23:30:00Z","Europe/Berlin"),"2026-01-01");const boundary=[{time:"2026-03-29T22:30:00Z"},{time:"2026-03-29T21:30:00Z"}];assert.deepEqual(historyScopeRows(boundary,{kind:"custom",from:"2026-03-29",to:"2026-03-29"},time,"Europe/Berlin"),[boundary[1]]);assert.equal(historyScopeRows(rows,{kind:"year"},time,"Europe/Berlin",new Date("2026-12-04T12:00Z")).at(-1).time.slice(0,10),"2026-01-01");assert.equal(validHistoryRange("2026-02-30","2026-03-01"),false);assert.equal(validHistoryRange("2026-12-04","2026-08-01"),false);});
test("load more preserves depth on refresh, reset deliberate",()=>{let n=historyVisibleCount(400);assert.equal(n,30);n=nextHistoryCount(400,n);n=nextHistoryCount(400,n);assert.equal(n,90);assert.equal(historyVisibleCount(401,n),90);assert.equal(historyVisibleCount(401,n,true),30);assert.equal(nextHistoryCount(94,n),94);assert.equal(nextHistoryCount(94,94),94);});
test("deep linked curve remains accessible beyond recent limit without duplicates",()=>{const result=boundedHistorySelection(rows,50,rows[200]);assert.equal(result.length,51);assert.equal(result.at(-1).id,"200");assert.equal(boundedHistorySelection(rows,50,rows[20]).length,50);});

import { FRONTEND_TEXT } from "../custom_components/sv_dashboard/static/i18n.js";
test("history menu localized in all 18 languages",()=>{const catalog=FRONTEND_TEXT.historyBrowser;assert.equal(Object.keys(catalog).length,18);for(const labels of Object.values(catalog)){assert.deepEqual(Object.keys(labels),Object.keys(catalog.en));for(const key of Object.keys(labels)){assert.ok(labels[key].trim());assert.deepEqual([...labels[key].matchAll(/\{\w+\}/g)].map(m=>m[0]).sort(),[...catalog.en[key].matchAll(/\{\w+\}/g)].map(m=>m[0]).sort());}}});

import fs from "node:fs";
test("generated compact cards use shared scope after canonical grouping",()=>{
    const read=name=>fs.readFileSync(new URL("../custom_components/sv_dashboard/static/"+name,import.meta.url),"utf8");
    assert.equal((read("sv_dashboard.js").match(/history_browser: true/g)||[]).length,2);
    assert.match(read("trip-history-card.js"),/insertOdometerGapRows\(serverTrips\)/);
    assert.match(read("charge-history-card.js"),/this\._setHistorySessions\(groupPluggedChargeSessions\(/);
    assert.match(read("charge-history-card.js"),/archive_charges/);
    const sensor=fs.readFileSync(new URL("../custom_components/sv_dashboard/sensor.py",import.meta.url),"utf8");
    assert.match(sensor,/"archive_trip_rows":/);
    assert.match(sensor,/"archive_charges": rows if not status\["server_history_ready"\] else \[\]/);
    assert.match(sensor,/"charges": rows if status\["server_history_ready"\] else \[\]/);
});
