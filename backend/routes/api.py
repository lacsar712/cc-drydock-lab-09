"""JSON API for 坞检台 main chain."""
from __future__ import annotations

import json
from typing import Any, Callable

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from auth import audit_actor, require_write
from services.defect_triage import confirm_defect, grade_defect, list_defects
from services.detention_box import list_vault_items, place_in_vault, release_vault_item
from services.dock_gate import (
    BONE_TAG,
    DockGateBlocked,
    gate_cut_view,
    passed_raise_set,
    reconcile_shadow_09,
    try_mark_shadow_green,
)
from services.dock_intake import advance_application, create_application, list_applications
from services.exit_survey import complete_survey, create_survey, list_surveys
from services.hull_thickness import list_readings, record_reading, thickness_alert_board
from services.repair_ticket import close_work_order, list_work_orders, open_work_order
from services.seaworth_cert import create_draft, issue_formal_from_draft, list_certificates
from services.ship_registry import create_ship, get_ship, list_ships, ship_summary, update_ship_status


async def _parse_json(request: Request) -> dict[str, Any]:
    try:
        body = await request.body()
        if not body:
            return {}
        return json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


async def _write_guard(request: Request) -> JSONResponse | None:
    return require_write(request)


async def ships_list(request: Request) -> JSONResponse:
    status = request.query_params.get("status")
    return JSONResponse({"items": list_ships(status)})


async def ships_detail(request: Request) -> JSONResponse:
    ship_id = int(request.path_params["ship_id"])
    row = get_ship(ship_id)
    if not row:
        return JSONResponse({"error": "未找到"}, status_code=404)
    return JSONResponse(row)


async def ships_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = create_ship(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def ships_status(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    ship_id = int(request.path_params["ship_id"])
    payload = await _parse_json(request)
    try:
        row = await run_in_threadpool(
            update_ship_status, ship_id, payload.get("dock_status", ""), audit_actor(request)
        )
    except DockGateBlocked as exc:
        # drydock-09：贯验未过禁抬坞态闸 → 409 + 驳回章编号/同票票号
        return JSONResponse(exc.to_payload(), status_code=409)
    if row is None:
        return JSONResponse({"error": "未找到"}, status_code=404)
    return JSONResponse({"ok": True, "item": row})


async def dock_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_applications(sid)})


async def dock_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    try:
        row = create_application(payload, audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def dock_advance(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    app_id = int(request.path_params["app_id"])
    payload = await _parse_json(request)
    row = advance_application(app_id, payload.get("status", ""), audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def thickness_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_readings(sid), "alerts": thickness_alert_board()})


async def thickness_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = record_reading(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def defects_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_defects(sid)})


async def defects_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    try:
        row = grade_defect(payload, audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def defects_confirm(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    defect_id = int(request.path_params["defect_id"])
    row = confirm_defect(defect_id, audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def workorders_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_work_orders(sid)})


async def workorders_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = open_work_order(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def workorders_close(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    wo_id = int(request.path_params["wo_id"])
    row = close_work_order(wo_id, audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def certs_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_certificates(sid)})


async def certs_draft(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = create_draft(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def certs_issue(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    draft_id = int(request.path_params["draft_id"])
    payload = await _parse_json(request)
    try:
        row = issue_formal_from_draft(draft_id, payload.get("cert_no", ""), audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row})


async def vault_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_vault_items(sid)})


async def vault_place(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = place_in_vault(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def vault_release(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    vault_id = int(request.path_params["vault_id"])
    row = release_vault_item(vault_id, audit_actor(request))
    return JSONResponse({"ok": True, "item": row})


async def survey_list(request: Request) -> JSONResponse:
    ship_id = request.query_params.get("ship_id")
    sid = int(ship_id) if ship_id else None
    return JSONResponse({"items": list_surveys(sid)})


async def survey_create(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    row = create_survey(payload, audit_actor(request))
    return JSONResponse({"ok": True, "item": row}, status_code=201)


async def survey_complete(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    survey_id = int(request.path_params["survey_id"])
    try:
        row = await run_in_threadpool(complete_survey, survey_id, audit_actor(request))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": row})


# ---------------------------------------------------------------------------
# drydock-09：贯验未过禁抬坞态闸 · 09 切口 / 已过可抬读集 / 影子对账
# ---------------------------------------------------------------------------

async def dd_f09_cut(request: Request) -> JSONResponse:
    ship_id_raw = request.query_params.get("ship_id")
    ship_name = request.query_params.get("ship_name") or "海岚号"
    ship_id = int(ship_id_raw) if ship_id_raw else None
    return JSONResponse(gate_cut_view(ship_id=ship_id, ship_name=ship_name))


async def dd_f09_passed_raise_set(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "track": "snapshot",
            "track_form": "形态A：坞检快照表闸键 + 已过可抬集合读集",
            "bone_tag": BONE_TAG,
            "tail_sign": "drydock-09",
            "items": passed_raise_set(),
        }
    )


async def dd_f09_reconcile(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    payload = await _parse_json(request)
    ship_id = int(payload.get("ship_id") or request.query_params.get("ship_id") or 1)
    report = await run_in_threadpool(
        reconcile_shadow_09, ship_id, audit_actor(request) or "shadow_reconcile_09"
    )
    return JSONResponse({"ok": True, "report": report})


async def dd_f09_shadow_mark_green(request: Request) -> JSONResponse:
    denied = await _write_guard(request)
    if denied:
        return denied
    shadow_id = int(request.path_params["shadow_id"])
    try:
        row = await run_in_threadpool(
            try_mark_shadow_green, shadow_id, audit_actor(request)
        )
    except DockGateBlocked as exc:
        return JSONResponse(exc.to_payload(), status_code=409)
    return JSONResponse({"ok": True, "item": row})


async def dashboard(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "ship_status_breakdown": ship_summary(),
            "thickness_alerts": thickness_alert_board(),
        }
    )


api_routes = [
    Route("/api/dashboard", dashboard, methods=["GET"]),
    Route("/api/ships", ships_list, methods=["GET"]),
    Route("/api/ships", ships_create, methods=["POST"]),
    Route("/api/ships/{ship_id:int}", ships_detail, methods=["GET"]),
    Route("/api/ships/{ship_id:int}/status", ships_status, methods=["POST"]),
    Route("/api/dock-applications", dock_list, methods=["GET"]),
    Route("/api/dock-applications", dock_create, methods=["POST"]),
    Route("/api/dock-applications/{app_id:int}/advance", dock_advance, methods=["POST"]),
    Route("/api/thickness", thickness_list, methods=["GET"]),
    Route("/api/thickness", thickness_create, methods=["POST"]),
    Route("/api/defects", defects_list, methods=["GET"]),
    Route("/api/defects", defects_create, methods=["POST"]),
    Route("/api/defects/{defect_id:int}/confirm", defects_confirm, methods=["POST"]),
    Route("/api/work-orders", workorders_list, methods=["GET"]),
    Route("/api/work-orders", workorders_create, methods=["POST"]),
    Route("/api/work-orders/{wo_id:int}/close", workorders_close, methods=["POST"]),
    Route("/api/certificates", certs_list, methods=["GET"]),
    Route("/api/certificates/draft", certs_draft, methods=["POST"]),
    Route("/api/certificates/draft/{draft_id:int}/issue", certs_issue, methods=["POST"]),
    Route("/api/vault", vault_list, methods=["GET"]),
    Route("/api/vault", vault_place, methods=["POST"]),
    Route("/api/vault/{vault_id:int}/release", vault_release, methods=["POST"]),
    Route("/api/surveys", survey_list, methods=["GET"]),
    Route("/api/surveys", survey_create, methods=["POST"]),
    Route("/api/surveys/{survey_id:int}/complete", survey_complete, methods=["POST"]),
    # drydock-09 贯验未过禁抬坞态闸
    Route("/api/dd-f09/cut", dd_f09_cut, methods=["GET"]),
    Route("/api/dd-f09/passed-raise-set", dd_f09_passed_raise_set, methods=["GET"]),
    Route("/api/dd-f09/reconcile", dd_f09_reconcile, methods=["POST"]),
    Route(
        "/api/dd-f09/shadows/{shadow_id:int}/mark-green",
        dd_f09_shadow_mark_green,
        methods=["POST"],
    ),
]