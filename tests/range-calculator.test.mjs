import test from "node:test";
import assert from "node:assert/strict";
import {capacityFor,calculateRange,rangeKm,speedTerm} from "../custom_components/sv_dashboard/static/range-calculator-core.js";
const model={mode:"fitted",base_rate:14,cold_slope:.2,startup_kwh:1.25,min_temperature_c:-5,max_temperature_c:20,holdout_error_rate:2};
const v={capacity:41.5,basis:"current",soh:93,referenceSoh:93,soc:100,reserve:10,temp:-4,target:240,speed:80,extra:0};
test("capacity is not reduced twice; new capacity applies SoH once",()=>{assert.equal(capacityFor(41.5,"current",93,93),41.5);assert.ok(Math.abs(capacityFor(44,"new",93,93)-40.92)<1e-8);assert.equal(capacityFor(44,"new",null,null),null);});
test("cold, reserve and route cost reduce range; startup is capped",()=>{const r=calculateRange(model,v);assert.equal(r.startup,1.25);assert.ok(r.shortfall>0);assert.ok(r.conservativeRange<r.range);assert.ok(calculateRange(model,{...v,temp:20}).range>r.range);assert.ok(calculateRange(model,{...v,target:5}).startup<r.startup);assert.equal(calculateRange(model,{...v,soc:5}).range,0);assert.ok(calculateRange(model,{...v,extra:20}).range<r.range);});
test("missing evidence never yields invented prediction",()=>{assert.equal(calculateRange(model,{...v,capacity:null}),null);assert.equal(calculateRange({mode:"scenario",reference_rate:20},v),null);assert.ok(calculateRange({mode:"scenario",reference_rate:20},{...v,referenceTemp:10}));});


test("four primary inputs are sliders and exact long distance remains editable",async()=>{const fs=await import("node:fs");const s=fs.readFileSync("custom_components/sv_dashboard/static/range-calculator-card.js","utf8");for(const key of ["soc","temp","target","reserve"])assert.match(s,new RegExp('_slider\\([^,]+,"'+key+'"'));assert.match(s,/_field\(t\.rangeCalcTarget/);});


test("v2 matches the nine specified temperature/speed reference calculations",()=>{
  const m={mode:"fitted",model_version:2,base_rate:15,cold_slope:.25,speed_slope:.8,startup_kwh:.75,min_temperature_c:-5,max_temperature_c:20,fast_distance_km:500,max_speed_kmh:120};
  const u={...v,capacity:40,basis:"current",soc:100,reserve:10,extra:0};
  for(const [temp,values] of [[20,[240,198.7,171.4]],[5,[202.9,172.2,151.1]],[-5,[176.2,152.5,135.6]]]){
    for(const [index,speed] of [50,80,100].entries()){
      const r=calculateRange(m,{...u,temp,speed});
      assert.ok(Math.abs(r.range-values[index])<=.2,JSON.stringify({temp,speed,r}));
    }
  }
  assert.ok(Math.abs(calculateRange(m,{...u,soc:50,temp:5,speed:80}).range-75.2)<.2);
  assert.equal(calculateRange({...m,fast_distance_km:99},{...u,temp:5,speed:80}).extrapolated,true);
  assert.equal(speedTerm(50),0);assert.equal(speedTerm(130),14.4);
  assert.equal(rangeKm("100","mi"),160.9344);assert.equal(rangeKm("0","km"),0);
  assert.equal(rangeKm("unavailable","km"),null);assert.equal(rangeKm(100,null),null);
  const old=calculateRange(model,{...v,temp:5,speed:80});
  assert.equal(old.running,16);
  const legacyScenario={mode:"scenario",reference_rate:18,reference_temperature_c:15};
  assert.equal(calculateRange(legacyScenario,{...u,temp:15,speed:50}).running,18);
  const newScenario={...legacyScenario,speed_slope:.7,reference_speed_term:speedTerm(80)};
  assert.equal(calculateRange(newScenario,{...u,temp:15,speed:80}).running,18);
  assert.ok(calculateRange(newScenario,{...u,temp:15,speed:100}).running>18);
});


test("range and comparison are connected through the existing vehicle strategy", async () => {
  const fs = await import("node:fs");
  const strategy = fs.readFileSync("custom_components/sv_dashboard/static/sv_dashboard.js", "utf8");
  assert.match(strategy, /range_entity: entity\("autonomy"\)/);
  assert.match(strategy, /compare_dc: !supportsDualEnergy/);
});
