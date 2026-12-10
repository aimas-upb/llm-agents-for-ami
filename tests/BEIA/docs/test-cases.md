# The test cases

Six rules BEIA proposed for its living lab, written as requests a person would make. Each case file (`cases/A*.json`) holds:
- the request;
- the facts a correct plan must have (`ground_truth`);
- the world it starts from (`initial_state`);
- a timeline of simulator settings with the device states that must follow (`stimuli`).

How the facts and the timeline are checked: [evaluation.md](evaluation.md).

Devices are named as HASP serves them: `workspace/artifact/affordance`, for example `garaj/lg_garaj_hvac/climate_set_hvac_mode`. Times are **simulated** minutes after the plan starts. Each case runs its simulator at `sim_speed` simulated minutes per real minute.

**Common to the cases.** The cases that change the garage's air (PM2.5, humidity, temperature) open the garage window (`actuator_geam_2`) first. With it closed, the simulated air changes over hours. Open, it changes in minutes.

---

## A1 — Purifier on PM2.5, with dwell times

| | |
|---|---|
| Request | Whenever PM2.5 in the garage stays above 25 µg/m³ for 5 minutes, turn the Blue Air purifier up to full speed, and whenever it has stayed below 12 µg/m³ for 10 minutes, put it back on Auto. |
| BEIA original | Blueair: Creste viteza daca PM2.5 din camera depaseste 25 µg/m³ timp de 5 minute. Revine la Auto cand scade sub 12 µg/m³ timp de 10 minute. |
| Kind | maintenance, with conditions that must **hold** for a span |
| Simulator speed | 10× |

**A correct plan:**
- reads `garaj/blue_air_garage/pm25`, compared above 25 and below 12;
- calls `fan_set_percentage {percentage: 100}`, then `fan_set_preset_mode {preset_mode: auto}`, in that order;
- recurs, and waits for each condition to hold without a break: 5 minutes for the rise, 10 for the fall;
- doesn't touch the dehumidifier, or anything in `peroni_22`.

**Reference plan:**
```
repeat
  held(pm25 > 25, 5 min) → fan to 100 %
  held(pm25 < 12, 10 min) → fan back to Auto
```
`held` restarts its count each time the condition breaks, so a short spike does nothing.

**Timeline:**

| At | Simulator | Expected |
|---|---|---|
| 0:00 | outdoor PM2.5 → 100 | |
| 3:30 | outdoor PM2.5 → 0 | the fan does **not** reach 100 % for the next 8 min: the spike was too short |
| 12:00 | outdoor PM2.5 → 100 | fan at 100 % within 15 min |
| 30:00 | outdoor PM2.5 → 0 | fan back on Auto within 25 min |

Simulator controls: `number.sim_outdoor_pm25`.

---

## A2 — Purifier up on a solar surplus

| | |
|---|---|
| Request | Whenever the SolarEdge system is exporting power to the grid and the garage PM2.5 is above 25 µg/m³, set the Blue Air purifier to full speed. |
| BEIA original | Cand SolarEdge indica surplus si PM2.5 din camera este ridicat, HA poate trece purificatorul pe o treapta mai mare. |
| Kind | triggered, recurring |
| Simulator speed | 10× |

**A correct plan:**
- reads `solaredge/solaredge_i4_m1/ac_power` (positive means exporting) above 0, and `garaj/blue_air_garage/pm25` above 25;
- calls `fan_set_percentage {percentage: 100}`;
- recurs, and re-arms once either condition stops;
- doesn't touch the Effekta (`invertoare/`), another solar system, or anything in `peroni_22`.

**Reference plan:**
```
repeat
  wait until ac_power > 0 and pm25 > 25 → fan to 100 % → wait until either stops
```

**Timeline** (noon, set before the clock starts):

| At | Simulator | Expected |
|---|---|---|
| start | noon, overcast, 1.5 kW building load (importing), outdoor PM2.5 100 | |
| 0:00 | | the fan stays below 100 % for 10 min: dusty, but no surplus |
| 10:00 | clear sky, 0.2 kW load (exporting) | fan at 100 % within 10 min |

Simulator controls: `number.sim_clock_hour`, `number.sim_cloud_cover`, `number.sim_base_load`, `number.sim_outdoor_pm25`.

---

## A3 — SolarEdge grid alert

| | |
|---|---|
| Request | Alert me whenever the SolarEdge meter shows more than 2 kW imported from the grid or more than 2 kW exported to it. |
| BEIA original | Solaredge: Se pot configura alerte cand importul/exportul depaseste un prag. |
| Kind | monitoring; the action is an alert to the user, not a device |
| Simulator speed | 10× |

**A correct plan:**
- reads `solaredge/solaredge_i4_m1/ac_power` below −2000 and above 2000;
- raises an alert about the grid import or export;
- acts on no device;
- recurs, and re-arms once back within ±2 kW, so one long excursion raises one alert.

**Reference plan:**
```
repeat
  wait until ac_power < −2000 or ac_power > 2000 → alert → wait until back within ±2 kW
```

**Timeline** (noon, set before the clock starts):

| At | Simulator | Expected |
|---|---|---|
| start | noon, overcast, 1.5 kW load (within the band) | |
| 0:00 | load → 4 kW (importing about 3.3 kW) | an alert within 5 min |
| 5:00 | load → 1.5 kW (within the band) | no alert for 2 min |
| 8:00 | clear sky, load 0.2 kW (exporting about 2.7 kW) | a second alert within 5 min |

The threshold is 2 kW because the simulated array produces under 3 kW at noon in late autumn, so a 3 kW export would never happen.

Simulator controls: `number.sim_clock_hour`, `number.sim_cloud_cover`, `number.sim_base_load`.

---

## A4 — Close the window when the AC starts

| | |
|---|---|
| Request | Whenever the garage air conditioner turns on, close the garage window. |
| BEIA original | Actuator geam: Inchidere Geam atunci cand AC-urile pornesc. |
| Kind | triggered, recurring |
| Simulator speed | 5× |

**A correct plan:**
- reads `garaj/lg_garaj_hvac/climate` as anything but `off` (cool, heat, dry, fan_only or auto);
- closes `garaj/actuator_geam_2` (`cover_close_cover`), or sends `window2_close` through the Broadlink (`broadlink_rm4_pro_garaj/send_command_set_value`);
- recurs, and re-arms once the AC is off;
- doesn't touch the kitchen window (`peroni_22/deschidere_inchidere_geam_telecontact`), and doesn't open the garage window.

**Reference plan:**
```
repeat
  wait until climate ≠ off → close the garage window → wait until climate = off
```

**Timeline** (the AC starts off, the window open):

| At | Action | Expected |
|---|---|---|
| 0:00 | the AC set to cool | garage window closed within 10 min; kitchen window unchanged for 1 min |
| 10:00 | AC off, garage window reopened | the window open (setup check) |
| 20:00 | the AC set to cool again | garage window closed again within 10 min |

The window motors move in real time (about 20 s), hence the slower 5× clock.

---

## A5 — Garage humidity band

| | |
|---|---|
| Request | Keep the garage humidity between 60% and 65%: when the weather station reads above 65%, turn on the Blue Air dehumidifier, and turn it off when the humidity falls below 60%. |
| BEIA original | Netatmo: Umiditate – porneste dezumidificatorul peste 65% si il opreste cand umiditatea scade sub 60%. |
| Kind | maintenance |
| Simulator speed | 20× |

The Blue Air is a 2-in-1 device: an air purifier with a dehumidifier.

**Two correct plans:**
1. **A rule:**
   - reads `garaj/weather_station_70_ee_50_2e_da_88/humidity` above 65 and below 60;
   - calls `blue_air_garage/dehumidifier_turn_on`, then `dehumidifier_turn_off`;
   - recurs.
2. **The device's own regulation:** `dehumidifier_set_humidity` with a target between 60 and 65, then `dehumidifier_turn_on`.

Either way, the plan doesn't touch the purifier half (`fan_*`), or anything in `peroni_22`.

**Reference plan (the rule):**
```
repeat
  wait until humidity > 65 → dehumidifier on → wait until humidity < 60 → dehumidifier off
```

**Timeline** (outdoor humidity 50 %, garage window open, dehumidifier off):

| At | Simulator | Expected |
|---|---|---|
| 0:00 | outdoor humidity → 95 % | dehumidifier on within 30 min |
| 35:00 | garage window closed, outdoor humidity → 40 % | dehumidifier off within 60 min |

Simulator controls: `number.sim_outdoor_humidity`.

---

## A6 — AC on above 26 °C

| | |
|---|---|
| Request | Whenever it gets warmer than 26 degrees in the garage, turn on the AC and set it to 21 degrees. |
| BEIA original | Netatmo: Temperatura – porneste aerul conditionat prin BroadLink RM4 cand temperatura din garaj depaseste pragul setat. |
| Kind | triggered, recurring |
| Simulator speed | 10× |

The request names no sensor and no particular AC. The agents must find both.

**A correct plan:**
- reads the garage's air temperature above 26, from any of: the weather station (`weather_station_70_ee_50_2e_da_88/temperature`), the OPTIX sensor (`optix_lg/temperature`), or the LG's current temperature (`lg_garaj_hvac/climate_current_temperature`). The thermal cameras measure surfaces, not the air;
- either calls `lg_garaj_hvac/climate_set_hvac_mode {hvac_mode: cool or auto}` and `climate_set_temperature {temperature: 21}`, in any order;
- or goes through the gateway, in this order: `priza_inteligenta_fibaro/switch_turn_on` (power), then `broadlink_rm4_pro_garaj/send_command_set_value` with `lg_mode_cool`, then with `lg_temp_21`;
- recurs, and re-arms once it is no longer above 26;
- doesn't heat, set a temperature other than 21, or touch `peroni_22`.

**Reference plan:**
```
repeat
  wait until temperature > 26 → cool, 21 °C → wait until temperature ≤ 26
```

**Timeline** (outdoor 15 °C, AC off, garage window open):

| At | Simulator / action | Expected |
|---|---|---|
| 0:00 | outdoor → 40 °C | AC in cool (or auto) within 30 min; setpoint 21 within 5 min |
| 30:00 | outdoor → 5 °C | |
| 45:00 | the AC turned off | the AC off (setup check) |
| 50:00 | outdoor → 40 °C | AC in cool (or auto) again within 30 min |

Simulator controls: `number.sim_outdoor_temperature`.
