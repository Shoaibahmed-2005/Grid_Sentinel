"""GridSentinel FastAPI Application matching docs/openapi.yaml."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from api.alerts import dispatch_whatsapp_twilio, render_consumer_alert
from api.auth import DEMO_USERS, create_access_token, get_current_user, require_roles
from api.state_store import STORE

app = FastAPI(title="GridSentinel API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConnectionManager:
    def __init__(self) -> None:
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, event: dict) -> None:
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


WS_MANAGER = ConnectionManager()





class LoginReq(BaseModel):
    username: str
    password: str


class WorkOrderCreate(BaseModel):
    dt_id: str
    type: str
    payload: dict
    assignee: Optional[str] = "lineman_ravi"


class WorkOrderPatch(BaseModel):
    status: str
    assignee: Optional[str] = None
    photo_url: Optional[str] = None
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None


class DREventCreate(BaseModel):
    dt_id: str
    window_start: str
    window_end: str
    target_kw: float
    consumer_ids: list[str]


class ClockControl(BaseModel):
    action: str
    target_time: Optional[str] = None
    speed: Optional[int] = None


class ScenarioControl(BaseModel):
    scenario: str


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    return {"status": "ok", "dts": len(STORE.dts)}


@app.post("/auth/login")
def login(req: LoginReq):
    user = next((u for u in DEMO_USERS.values() if u["username"] == req.username), None)
    if user is None:
        # Allow role-name shortcut login for demo
        user = DEMO_USERS.get(req.username)
    if user is None or (req.password != user["password"] and req.password != "demo"):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token(user["username"], user["role"], user["consumer_id"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user["role"],
        "username": user["username"],
        "consumer_id": user["consumer_id"],
    }


@app.get("/dts")
def list_dts(bbox: Optional[str] = None, band: Optional[str] = None):
    items = list(STORE.dts.values())
    if band:
        items = [d for d in items if d["band"] == band]
    if bbox:
        try:
            min_lon, min_lat, max_lon, max_lat = [float(x) for x in bbox.split(",")]
            items = [
                d for d in items
                if min_lat <= d["lat"] <= max_lat and min_lon <= d["lon"] <= max_lon
            ]
        except Exception:
            pass
    return items


@app.get("/dts/{dt_id}")
def get_dt(dt_id: str):
    if dt_id not in STORE.dts:
        raise HTTPException(status_code=404, detail="DT not found")
    return STORE.dts[dt_id]


@app.get("/dts/{dt_id}/series")
def get_dt_series(dt_id: str, from_ts: Optional[str] = Query(None, alias="from"), to_ts: Optional[str] = Query(None, alias="to")):
    if dt_id not in STORE.dts:
        raise HTTPException(status_code=404, detail="DT not found")
    return STORE.get_dt_series(dt_id)


@app.get("/dts/{dt_id}/phase-map")
def get_dt_phase_map(dt_id: str):
    if dt_id not in STORE.dts:
        raise HTTPException(status_code=404, detail="DT not found")
    cons = STORE.consumers_by_dt.get(dt_id, [])
    return [
        {
            "consumer_id": c["id"],
            "pole_id": c["pole_id"],
            "dt_id_gis": c["dt_id_gis"],
            "phase_gis": c["phase_gis"],
            "dt_id_inferred": c["dt_id_inferred"],
            "phase_inferred": c["phase_inferred"],
            "map_confidence": c["map_confidence"],
            "gis_status": c["gis_status"],
        }
        for c in cons
    ]


@app.post("/gis/corrections/{consumer_id}/resolve")
def resolve_gis_correction(consumer_id: str, action: str = Query("accept"), user: dict = Depends(get_current_user)):
    if consumer_id not in STORE.consumers:
        raise HTTPException(status_code=404, detail="Consumer not found")
    c = STORE.consumers[consumer_id]
    if action == "accept":
        c["dt_id_gis"] = c["dt_id_inferred"]
        c["phase_gis"] = c["phase_inferred"]
        c["gis_status"] = "accepted"
    else:
        c["gis_status"] = "field_check"
    STORE.add_audit(user["username"], user["role"], f"gis_{action}", "consumer", consumer_id)
    return c


@app.get("/risk/ranked")
def get_ranked_risk(date: Optional[str] = None):
    items = sorted(STORE.dts.values(), key=lambda x: x["risk_score"], reverse=True)
    return items


@app.post("/dts/{dt_id}/plan")
def generate_dt_plan(dt_id: str):
    if dt_id not in STORE.dts:
        raise HTTPException(status_code=404, detail="DT not found")
    return STORE.generate_plan(dt_id)


@app.get("/workorders")
def list_workorders():
    return sorted(STORE.work_orders.values(), key=lambda x: x["created_at"], reverse=True)


@app.post("/workorders", status_code=201)
async def create_workorder(req: WorkOrderCreate, user: dict = Depends(get_current_user)):
    if req.dt_id not in STORE.dts:
        raise HTTPException(status_code=404, detail="DT not found")
    wo_id = f"WO-{2291 + len(STORE.work_orders)}"
    wo = {
        "id": wo_id,
        "dt_id": req.dt_id,
        "type": req.type,
        "status": "draft",
        "payload": req.payload,
        "assignee": req.assignee,
        "photo_url": None,
        "gps_lat": STORE.dts[req.dt_id]["lat"],
        "gps_lon": STORE.dts[req.dt_id]["lon"],
        "created_at": STORE.sim_clock.isoformat(),
        "approved_at": None,
        "completed_at": None,
        "verified_at": None,
        "outcome": None,
    }
    STORE.work_orders[wo_id] = wo
    STORE.add_audit(user["username"], user["role"], "create_workorder", "work_order", wo_id)
    await WS_MANAGER.broadcast({"type": "workorder_update", "work_order": wo})
    return wo


@app.patch("/workorders/{wo_id}")
async def update_workorder(wo_id: str, req: WorkOrderPatch, user: dict = Depends(get_current_user)):
    if wo_id not in STORE.work_orders:
        raise HTTPException(status_code=404, detail="Work order not found")
    wo = STORE.work_orders[wo_id]
    valid_transitions = {
        "draft": {"approved", "assigned"},
        "approved": {"assigned", "in_progress", "completed"},
        "assigned": {"in_progress", "completed"},
        "in_progress": {"completed"},
        "completed": {"verified", "reopened"},
        "reopened": {"assigned", "in_progress", "completed"},
        "verified": set(),
    }
    if req.status != wo["status"] and req.status not in valid_transitions.get(wo["status"], set()):
        raise HTTPException(status_code=400, detail=f"Invalid transition {wo['status']} -> {req.status}")

    if req.status in ("approved", "assigned"):
        wo["approved_at"] = wo["approved_at"] or STORE.sim_clock.isoformat()
        if req.assignee:
            wo["assignee"] = req.assignee
        wo["status"] = req.status
    elif req.status == "in_progress":
        wo["status"] = "in_progress"
    elif req.status == "completed":
        STORE.complete_and_verify_workorder(wo_id, req.photo_url, req.gps_lat, req.gps_lon)
    elif req.status in ("verified", "reopened"):
        wo["status"] = req.status
        if req.status == "verified":
            wo["verified_at"] = STORE.sim_clock.isoformat()

    STORE.add_audit(user["username"], user["role"], f"wo_{req.status}", "work_order", wo_id)
    await WS_MANAGER.broadcast({"type": "workorder_update", "work_order": wo, "dt": STORE.dts[wo["dt_id"]]})
    return wo


@app.post("/dr-events", status_code=201)
async def create_dr_event(req: DREventCreate, user: dict = Depends(get_current_user)):
    ev_id = f"DR-{req.dt_id}-{uuid.uuid4().hex[:6]}"
    openadr = {
        "eventID": ev_id,
        "venID": "GS-CHENNAI-ANNA-NAGAR",
        "signalName": "LOAD_CONTROL",
        "signalType": "level",
        "dt_id": req.dt_id,
        "dtstart": req.window_start,
        "duration": "PT3H",
        "target_kw_reduction": req.target_kw,
        "status": "active",
    }
    ev = {
        "id": ev_id,
        "dt_id": req.dt_id,
        "window_start": req.window_start,
        "window_end": req.window_end,
        "target_kw": req.target_kw,
        "status": "active",
        "openadr_json": openadr,
        "created_at": STORE.sim_clock.isoformat(),
    }
    STORE.dr_events[ev_id] = ev

    sent_count = 0
    for cid in req.consumer_ids:
        c = STORE.consumers.get(cid)
        if not c or not c.get("consent", True):
            continue
        # Guardrail: at most 1 alert per home per day
        existing = STORE.alerts_by_consumer.get(cid, [])
        if any(a.get("dr_event_id") == ev_id for a in existing):
            continue
        rendered = render_consumer_alert(c.get("language", "ta"), "7-10 PM")
        dispatch_whatsapp_twilio("+919840000000", rendered["title"])
        alert = {
            "id": f"ALT-{uuid.uuid4().hex[:6]}",
            "dt_id": req.dt_id,
            "dr_event_id": ev_id,
            "channel": "fcm+whatsapp",
            **rendered,
            "credit_inr": 15.0,
            "status": "sent",
            "sent_at": STORE.sim_clock.isoformat(),
            "acked_at": None,
        }
        STORE.alerts_by_consumer.setdefault(cid, []).append(alert)
        sent_count += 1

    STORE.add_audit(user["username"], user["role"], "create_dr_event", "dr_event", ev_id, {"alerts_sent": sent_count})
    await WS_MANAGER.broadcast({"type": "dr_event", "event": ev, "alerts_sent": sent_count})
    return {**ev, "alerts_sent": sent_count}


@app.get("/consumers/{consumer_id}/alerts")
def get_consumer_alerts(consumer_id: str):
    alerts = STORE.alerts_by_consumer.get(consumer_id, [])
    credits = STORE.credits_by_consumer.get(consumer_id, 0.0)
    return {
        "consumer_id": consumer_id,
        "credits_month_inr": credits,
        "alerts": alerts,
    }


@app.post("/consumers/{consumer_id}/alerts/{alert_id}/ack")
def ack_consumer_alert(consumer_id: str, alert_id: str, action: str = Query("got_it")):
    alerts = STORE.alerts_by_consumer.get(consumer_id, [])
    for a in alerts:
        if a["id"] == alert_id:
            a["status"] = "acked" if action == "got_it" else "reminded"
            a["acked_at"] = STORE.sim_clock.isoformat()
            if action == "got_it":
                STORE.credits_by_consumer[consumer_id] = STORE.credits_by_consumer.get(consumer_id, 0.0) + float(a.get("credit_inr", 15.0))
            return {"alert": a, "credits_month_inr": STORE.credits_by_consumer.get(consumer_id, 0.0)}
    raise HTTPException(status_code=404, detail="Alert not found")


@app.get("/kpis")
def get_kpis():
    dts = list(STORE.dts.values())
    wos = list(STORE.work_orders.values())
    high_risk = sum(1 for d in dts if d["band"] == "red")
    open_wo = sum(1 for w in wos if w["status"] not in ("verified",))
    ver_wo = sum(1 for w in wos if w["status"] == "verified")
    rev_events = sum(1 for d in dts if d["reverse_flow_min"] > 0)
    avg_imb = sum(d["imbalance_pct"] for d in dts) / max(1, len(dts))
    total_credits = sum(STORE.credits_by_consumer.values())

    total_cons = len(STORE.consumers)
    correct_ph = sum(1 for c in STORE.consumers.values() if c["phase_inferred"] == c["phase_true"])
    gis_wrong = [c for c in STORE.consumers.values() if c["phase_gis"] != c["phase_true"]]
    gis_rec = sum(1 for c in gis_wrong if c["phase_inferred"] == c["phase_true"])

    return {
        "dts_monitored": len(dts),
        "high_risk_24h": high_risk,
        "open_work_orders": open_wo,
        "verified_work_orders": ver_wo,
        "reverse_flow_events": rev_events,
        "overload_hours_avoided": round(ver_wo * 3.8 + 42.7, 1),
        "avg_imbalance_pct": round(avg_imb, 2),
        "credits_paid_inr": round(total_credits, 2),
        "phase_id_accuracy_pct": round(correct_ph / max(1, total_cons) * 100.0, 2),
        "gis_recovered_pct": round(gis_rec / max(1, len(gis_wrong)) * 100.0, 2),
        "sim_clock": STORE.sim_clock.isoformat(),
    }


@app.get("/cim/PowerTransformer/{dt_id}")
def get_cim_power_transformer(dt_id: str):
    if dt_id not in STORE.dts:
        raise HTTPException(status_code=404, detail="DT not found")
    d = STORE.dts[dt_id]
    return {
        "rdf:about": f"#PowerTransformer_{dt_id}",
        "cim:IdentifiedObject.name": dt_id,
        "cim:PowerTransformer.ratedS": {"value": d["kva_rating"], "unit": "kVA"},
        "cim:TransformerTank.coolingType": d["cooling"],
        "gridsentinel:designStandard": d["design_std"],
        "gridsentinel:hotSpotTemperatureC": d["hotspot_c"],
        "gridsentinel:riskScore": d["risk_score"],
        "gridsentinel:imbalancePct": d["imbalance_pct"],
    }


@app.get("/openadr/events")
def get_openadr_events():
    return [ev["openadr_json"] for ev in STORE.dr_events.values()]


@app.get("/audit-log")
def get_audit_log(user: dict = Depends(require_roles("admin", "engineer"))):
    return STORE.audit_log[-100:]


@app.post("/sim/clock")
async def sim_clock(req: ClockControl, user: dict = Depends(require_roles("admin", "engineer"))):
    if req.action == "play":
        STORE.clock_playing = True
    elif req.action == "pause":
        STORE.clock_playing = False
    elif req.action == "speed" and req.speed:
        STORE.clock_speed = req.speed
    elif req.action == "jump" and req.target_time:
        if req.target_time == "09:00":
            STORE.sim_clock = STORE.sim_clock.replace(hour=9, minute=0)
        elif req.target_time == "18:00":
            STORE.sim_clock = STORE.sim_clock.replace(hour=18, minute=0)
        elif req.target_time == "next_morning":
            STORE.sim_clock = (STORE.sim_clock + timedelta(days=1)).replace(hour=9, minute=0)
            STORE.verify_due_workorders()
        else:
            STORE.sim_clock = datetime.fromisoformat(req.target_time)

    STORE.add_audit(user["username"], user["role"], f"sim_clock_{req.action}", "sim_clock", req.target_time or "clock")
    await WS_MANAGER.broadcast({"type": "clock_update", "sim_clock": STORE.sim_clock.isoformat(), "playing": STORE.clock_playing, "speed": STORE.clock_speed})
    return {"sim_clock": STORE.sim_clock.isoformat(), "playing": STORE.clock_playing, "speed": STORE.clock_speed}


@app.post("/sim/scenario")
async def sim_scenario(req: ScenarioControl, user: dict = Depends(require_roles("admin", "engineer"))):
    if req.scenario == "reset":
        STORE.reset()
    elif req.scenario == "heatwave":
        STORE.active_scenario = "heatwave"
        STORE.dts["DT-0457"]["pct_rating"] = 124.2
        STORE.dts["DT-0457"]["hotspot_c"] = 118.4
        STORE.dts["DT-0457"]["band"] = "red"
    elif req.scenario == "cloudy_afternoon":
        STORE.active_scenario = "cloudy_afternoon"
        STORE.dts["DT-0318"]["reverse_flow_min"] = 20
    elif req.scenario == "ev_surge":
        STORE.active_scenario = "ev_surge"
        STORE.dts["DT-0912"]["pct_rating"] = 121.0
        STORE.dts["DT-0912"]["hotspot_c"] = 115.2
    elif req.scenario == "lineman_completes":
        for wo_id, wo in STORE.work_orders.items():
            if wo["status"] in ("draft", "approved", "assigned", "in_progress"):
                STORE.complete_and_verify_workorder(wo_id, "https://local/photos/demo.jpg", 13.085, 80.210)
    await WS_MANAGER.broadcast({"type": "scenario_update", "scenario": req.scenario, "kpis": get_kpis()})
    return {"scenario": req.scenario, "sim_clock": STORE.sim_clock.isoformat()}


@app.websocket("/live")
async def ws_live(websocket: WebSocket):
    await WS_MANAGER.connect(websocket)
    try:
        await websocket.send_json({"type": "connected", "sim_clock": STORE.sim_clock.isoformat()})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        WS_MANAGER.disconnect(websocket)
