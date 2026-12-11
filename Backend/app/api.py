import logging
import re
from datetime import datetime, timezone

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import Response

from app.accounts import (
    GENERIC_RESET,
    accept_invite,
    assert_double_submit,
    assert_origin,
    assert_session_csrf,
    authenticate,
    deliver_invite,
    issue_csrf,
    load_actor_from_session,
    request_reset,
    reset_password,
    revoke_current,
)
from app.config import get_settings
from app.limit import hit_shared
from app.db import tx
from app.errors import AppError
from app.files import clean_name
from app.operations import (
    add_holiday,
    audience_preview,
    calendar,
    check_in,
    check_out,
    correct_attendance,
    create_announcement,
    create_candidate,
    create_leave,
    create_salary,
    create_task,
    cv_url,
    dashboard,
    decide_leave,
    delete_holiday,
    employee_summary,
    get_candidate,
    list_announcements,
    list_attendance_records,
    my_today,
    list_candidates,
    list_holidays,
    list_leaves,
    list_performance,
    list_salary,
    list_tasks,
    save_cv,
    save_performance,
    settings_view,
    today_list,
    update_candidate,
    update_salary,
    update_settings,
    update_task,
    update_task_status,
)
from app.people import (
    appoint_manager,
    assign_by_email,
    create_employee,
    create_team,
    department_detail,
    finish_replace,
    list_employees,
    visible_employee_by_slug,
    list_teams,
    photo_url,
    read_local_file,
    save_photo,
    update_employee,
    visible_employee,
)
from app.schemas import (
    AccessBatchIn,
    AccessUpdate,
    AssignEmailIn,
    AnnouncementIn,
    CandidateIn,
    CandidatePatch,
    CorrectionIn,
    DecisionIn,
    DelegateIn,
    EmployeeIn,
    EmployeePatch,
    HolidayIn,
    LeaveIn,
    LoginIn,
    PasswordChangeIn,
    RecoveryIn,
    ManagerIn,
    ReviewIn,
    SalaryIn,
    SalaryUpdate,
    SettingsIn,
    StatusIn,
    TaskIn,
    TaskPatch,
    TeamIn,
)
from app.storage import get_storage

logger = logging.getLogger("westcrew")
router = APIRouter(prefix="/api")
PHONE = re.compile(r"[0-9+\-() ]{7,20}")


def _now(request: Request) -> datetime:
    if get_settings().app_env == "test":
        raw = request.headers.get("x-test-now")
        if raw:
            try:
                parsed = datetime.fromisoformat(raw)
            except ValueError:
                raise AppError(422, "The test clock is invalid.") from None
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def protected(request: Request, callback):
    raw = request.cookies.get("__Host-westcrew_session", "")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        assert_origin(request)
    with tx(readonly=request.method in {"GET", "HEAD"}) as conn:
        actor = load_actor_from_session(conn, raw)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            assert_session_csrf(request, actor.pop("_csrf_hash", ""))
        else:
            actor.pop("_csrf_hash", None)
        return callback(conn, actor, _now(request))


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "local"


def _limit_auth(request: Request, kind: str, email: str = "") -> None:
    settings = get_settings()
    if kind == "login":
        ip_limit = settings.auth_login_ip_limit
        email_limit = settings.auth_login_email_limit
        window = settings.auth_login_window_seconds
    else:
        ip_limit = settings.auth_recovery_ip_limit
        email_limit = settings.auth_recovery_email_limit
        window = settings.auth_recovery_window_seconds
    hit_shared(f"{kind}-ip:{_client_ip(request)}", ip_limit, window)
    if email:
        from app.accounts import digest

        hit_shared(f"{kind}-email:{digest(email.strip().lower())}", email_limit, window)


def _phone(value: str, field: str = "phone") -> None:
    if not PHONE.fullmatch(value.strip()):
        raise AppError(422, "Enter a valid phone number.", {field: "Use 7 to 20 digits, spaces, or + - ( )."})


def _cleanup(keys: list[str]) -> None:
    storage = get_storage()
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.warning("incomplete upload cleanup failed")


@router.get("/health")
def health():
    import re

    from app.config import get_settings

    settings = get_settings()
    region = ""
    match = re.search(r"([a-z]{2}-[a-z]+-\d)", settings.database_url)
    if match:
        region = match.group(1)
    return {
        "ok": True,
        "service": "westcrew-crm",
        "database_region": region or "unknown",
        "api_region": "local",
        "pool_max": settings.db_pool_max,
        "workers": 1,
    }


@router.get("/auth/csrf")
def auth_csrf(request: Request):
    token = issue_csrf()
    request.state.auth_cookies = {"csrf": token}
    return {"csrf_token": token}


@router.post("/auth/login")
def login(body: LoginIn, request: Request):
    assert_origin(request)
    assert_double_submit(request)
    _limit_auth(request, "login", str(body.email))
    with tx() as conn:
        result = authenticate(conn, str(body.email), body.password)
    request.state.auth_cookies = {"session": result["session"], "csrf": result["csrf"]}
    return result["employee"]


@router.post("/auth/logout")
def logout(request: Request):
    def handle(conn, actor, now):
        revoke_current(conn, request.cookies.get("__Host-westcrew_session", ""))
        request.state.auth_cookies = {"clear": True}
        return {"ok": True}

    return protected(request, handle)


@router.post("/auth/forgot")
def forgot(body: RecoveryIn, request: Request):
    assert_origin(request)
    assert_double_submit(request)
    _limit_auth(request, "recovery", str(body.email))
    with tx() as conn:
        request_reset(conn, str(body.email))
    return {"message": GENERIC_RESET}


@router.post("/auth/reset")
def reset_route(body: PasswordChangeIn, request: Request):
    assert_origin(request)
    assert_double_submit(request)
    _limit_auth(request, "recovery")
    with tx() as conn:
        reset_password(conn, body.token, body.password)
    return {"message": "Your password is updated. You can sign in."}


@router.post("/auth/invite")
def accept_invite_route(body: PasswordChangeIn, request: Request):
    assert_origin(request)
    assert_double_submit(request)
    _limit_auth(request, "recovery")
    with tx() as conn:
        accept_invite(conn, body.token, body.password)
    return {"message": "Your password is saved. You can sign in."}


@router.get("/me")
def me(request: Request):
    def handle(conn, actor, now):
        from app.access import capabilities

        public = {key: value for key, value in actor.items() if not str(key).startswith("_")}
        public["capabilities"] = capabilities(conn, actor)
        public["department_id"] = public.get("team_id")
        public["department_name"] = public.get("team_name")
        return public

    return protected(request, handle)


@router.get("/teams")
def teams(request: Request):
    return protected(request, lambda conn, actor, now: list_teams(conn, actor))


@router.post("/teams")
def post_team(body: TeamIn, request: Request):
    return protected(request, lambda conn, actor, now: create_team(conn, actor, body.name))


@router.get("/teams/{team_id}")
def team_detail(team_id: str, request: Request):
    return protected(request, lambda conn, actor, now: department_detail(conn, actor, team_id))


@router.post("/teams/{team_id}/manager")
def team_manager(team_id: str, body: ManagerIn, request: Request):
    return protected(request, lambda conn, actor, now: appoint_manager(conn, actor, team_id, body.employee_id))


@router.get("/employees")
def employees(
    request: Request,
    search: str | None = None,
    role: str | None = None,
    team_id: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
    sort: str = "name",
):
    return protected(
        request,
        lambda conn, actor, now: list_employees(
            conn, actor, search=search, role=role, team_id=team_id, status=status, page=page, page_size=page_size, sort=sort
        ),
    )


@router.post("/employees")
def post_employee(body: EmployeeIn, request: Request):
    _phone(body.phone)
    return protected(request, lambda conn, actor, now: create_employee(conn, actor, body))


@router.get("/employees/by-slug/{slug}")
def employee_by_slug(slug: str, request: Request):
    return protected(request, lambda conn, actor, now: visible_employee_by_slug(conn, actor, slug))


@router.get("/employees/{employee_id}")
def employee_detail(employee_id: str, request: Request):
    return protected(request, lambda conn, actor, now: visible_employee(conn, actor, employee_id))


@router.get("/employees/{employee_id}/summary")
def employee_month(employee_id: str, request: Request, month: str | None = None):
    return protected(request, lambda conn, actor, now: employee_summary(conn, actor, employee_id, month, now))


@router.patch("/employees/{employee_id}")
def patch_employee(employee_id: str, body: EmployeePatch, request: Request):
    changes = body.model_dump(exclude_unset=True)
    if "phone" in changes and changes["phone"] is not None:
        _phone(changes["phone"])
    return protected(request, lambda conn, actor, now: update_employee(conn, actor, employee_id, changes))


@router.post("/employees/{employee_id}/invite")
def invite_employee(employee_id: str, request: Request):
    def handle(conn, actor, now):
        from app.access import require_action

        employee = visible_employee(conn, actor, employee_id)
        if str(actor["id"]) == str(employee["id"]):
            raise AppError(403, "You cannot invite yourself.")
        if actor["role"] != "CEO":
            if employee["role"] == "CEO" or str(employee.get("team_id")) != str(actor.get("team_id")):
                raise AppError(403, "You can only invite a user into your own department.")
            require_action(conn, actor, "employees.invite", actor.get("team_id"))
        deliver_invite(conn, employee)
        return {"message": "Invitation sent."}

    return protected(request, handle)


@router.post("/employees/{employee_id}/photo")
async def post_photo(employee_id: str, request: Request, file: UploadFile = File(...)):
    data = await file.read(get_settings().photo_max_bytes + 1)
    created: list[str] = []
    try:
        result = protected(
            request,
            lambda conn, actor, now: save_photo(conn, actor, employee_id, data, file.filename or "photo", created),
        )
    except Exception:
        _cleanup(created)
        raise
    finish_replace(result.get("old_key"), result.get("old_file_id"))
    return {"file_id": result["file_id"], "message": "Photo saved."}


@router.get("/employees/{employee_id}/photo")
def get_photo(employee_id: str, request: Request):
    return protected(request, lambda conn, actor, now: photo_url(conn, actor, employee_id))


@router.get("/settings")
def get_settings_route(request: Request):
    return protected(request, lambda conn, actor, now: settings_view(conn, actor))


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request):
    return protected(request, lambda conn, actor, now: update_settings(conn, actor, body))


@router.get("/holidays")
def holidays(request: Request):
    return protected(request, lambda conn, actor, now: list_holidays(conn))


@router.post("/holidays")
def post_holiday(body: HolidayIn, request: Request):
    return protected(request, lambda conn, actor, now: add_holiday(conn, actor, body))


@router.delete("/holidays/{holiday_id}")
def remove_holiday(holiday_id: str, request: Request):
    return protected(request, lambda conn, actor, now: delete_holiday(conn, actor, holiday_id))


@router.get("/attendance/mine")
def attendance_mine(request: Request):
    return protected(request, lambda conn, actor, now: my_today(conn, actor, now))


@router.post("/attendance/check-in")
def post_check_in(request: Request):
    return protected(request, lambda conn, actor, now: check_in(conn, actor, now))


@router.post("/attendance/check-out")
def post_check_out(request: Request):
    return protected(request, lambda conn, actor, now: check_out(conn, actor, now))


@router.post("/attendance/corrections")
def post_correction(body: CorrectionIn, request: Request):
    return protected(
        request,
        lambda conn, actor, now: correct_attendance(conn, actor, body.employee_id, body.shift_date, body.status),
    )


@router.get("/attendance/today")
def attendance_today(
    request: Request,
    bucket: str | None = None,
    team_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    return protected(
        request,
        lambda conn, actor, now: today_list(conn, actor, now, bucket, team_id, page, page_size),
    )


@router.get("/attendance/calendar")
def attendance_calendar(request: Request, employee_id: str, month: str | None = None):
    return protected(request, lambda conn, actor, now: calendar(conn, actor, employee_id, month, now))


@router.get("/attendance")
def attendance_records(
    request: Request,
    month: str | None = None,
    employee_id: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    return protected(
        request,
        lambda conn, actor, now: list_attendance_records(
            conn, actor, month=month, employee_id=employee_id, status=status, page=page, page_size=page_size, now=now
        ),
    )


@router.get("/leaves")
def leaves(request: Request, status: str | None = None, search: str | None = None, page: int = 1, page_size: int = 20):
    return protected(
        request,
        lambda conn, actor, now: list_leaves(conn, actor, status=status, search=search, page=page, page_size=page_size),
    )


@router.post("/leaves")
def post_leave(body: LeaveIn, request: Request):
    return protected(request, lambda conn, actor, now: create_leave(conn, actor, body))


@router.post("/leaves/{leave_id}/decision")
def post_decision(leave_id: str, body: DecisionIn, request: Request):
    return protected(request, lambda conn, actor, now: decide_leave(conn, actor, leave_id, body.decision, now))


@router.get("/candidates")
def candidates(
    request: Request,
    search: str | None = None,
    status: str | None = None,
    team_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    return protected(
        request,
        lambda conn, actor, now: list_candidates(
            conn, actor, search=search, status=status, team_id=team_id, page=page, page_size=page_size
        ),
    )


@router.post("/candidates")
def post_candidate(body: CandidateIn, request: Request):
    _phone(body.phone)
    return protected(request, lambda conn, actor, now: create_candidate(conn, actor, body))


@router.get("/candidates/{candidate_id}")
def candidate_detail(candidate_id: str, request: Request):
    return protected(request, lambda conn, actor, now: get_candidate(conn, actor, candidate_id))


@router.patch("/candidates/{candidate_id}")
def patch_candidate(candidate_id: str, body: CandidatePatch, request: Request):
    changes = body.model_dump(exclude_unset=True)
    return protected(request, lambda conn, actor, now: update_candidate(conn, actor, candidate_id, changes))


@router.post("/candidates/{candidate_id}/cv")
async def post_cv(candidate_id: str, request: Request, file: UploadFile = File(...)):
    data = await file.read(get_settings().cv_max_bytes + 1)
    created: list[str] = []
    try:
        result = protected(
            request,
            lambda conn, actor, now: save_cv(conn, actor, candidate_id, data, file.filename or "cv", created),
        )
    except Exception:
        _cleanup(created)
        raise
    finish_replace(result.get("old_key"), result.get("old_file_id"))
    return {"file_id": result["file_id"], "message": "CV saved."}


@router.get("/candidates/{candidate_id}/cv")
def get_cv(candidate_id: str, request: Request):
    return protected(request, lambda conn, actor, now: cv_url(conn, actor, candidate_id))


@router.get("/tasks")
def tasks(
    request: Request,
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    overdue: bool = False,
    assignee_id: str | None = None,
    team_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    return protected(
        request,
        lambda conn, actor, now: list_tasks(
            conn,
            actor,
            search=search,
            status=status,
            priority=priority,
            overdue=overdue,
            assignee_id=assignee_id,
            team_id=team_id,
            page=page,
            page_size=page_size,
            now=now,
        ),
    )


@router.post("/tasks")
def post_task(body: TaskIn, request: Request):
    return protected(request, lambda conn, actor, now: create_task(conn, actor, body, now))


@router.patch("/tasks/{task_id}")
def patch_task(task_id: str, body: TaskPatch, request: Request):
    changes = body.model_dump(exclude_unset=True)
    return protected(request, lambda conn, actor, now: update_task(conn, actor, task_id, changes, now))


@router.patch("/tasks/{task_id}/status")
def patch_task_status(task_id: str, body: StatusIn, request: Request):
    return protected(request, lambda conn, actor, now: update_task_status(conn, actor, task_id, body.status, now))


@router.get("/performance")
def performance(
    request: Request,
    month: str | None = None,
    team_id: str | None = None,
    employee_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    return protected(
        request,
        lambda conn, actor, now: list_performance(
            conn, actor, month=month, team_id=team_id, employee_id=employee_id, page=page, page_size=page_size, now=now
        ),
    )


@router.put("/performance")
def put_performance(body: ReviewIn, request: Request):
    return protected(request, lambda conn, actor, now: save_performance(conn, actor, body, now))


@router.get("/salary")
def salary(
    request: Request,
    month: str | None = None,
    employee_id: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    return protected(
        request,
        lambda conn, actor, now: list_salary(
            conn, actor, month=month, employee_id=employee_id, search=search, page=page, page_size=page_size, now=now
        ),
    )


@router.post("/salary")
def post_salary(body: SalaryIn, request: Request):
    return protected(request, lambda conn, actor, now: create_salary(conn, actor, body))


@router.put("/salary/{salary_id}")
def put_salary(salary_id: str, body: SalaryUpdate, request: Request):
    return protected(request, lambda conn, actor, now: update_salary(conn, actor, salary_id, body))


@router.get("/employees/{employee_id}/access")
def employee_access(employee_id: str, request: Request):
    def handle(conn, actor, now):
        from app.access import permission_rows
        from app.query import get_employee

        employee = get_employee(conn, employee_id)
        if employee is None:
            raise AppError(404, "We could not find that employee.")
        active_ceos = conn.execute(
            "SELECT count(*) AS n FROM employees WHERE role = 'CEO' AND status = 'Active'"
        ).fetchone()["n"]
        return {"employee": employee, "items": permission_rows(conn, actor, employee), "active_ceos": active_ceos}

    return protected(request, handle)


@router.put("/employees/{employee_id}/access")
def put_employee_access(employee_id: str, body: AccessUpdate, request: Request):
    def handle(conn, actor, now):
        from app.access import set_ceo_access
        from app.query import get_employee

        employee = get_employee(conn, employee_id)
        if employee is None:
            from app.errors import AppError

            raise AppError(404, "We could not find that employee.")
        set_ceo_access(conn, actor, employee, body.action, body.effect, body.can_delegate)
        from app.access import permission_rows

        return {"items": permission_rows(conn, actor, employee)}

    return protected(request, handle)


@router.put("/employees/{employee_id}/access/batch")
def put_access_batch(employee_id: str, body: AccessBatchIn, request: Request):
    def handle(conn, actor, now):
        from app.access import save_access_batch
        from app.query import get_employee

        employee = get_employee(conn, employee_id)
        if employee is None:
            raise AppError(404, "We could not find that employee.")
        return save_access_batch(
            conn,
            actor,
            employee,
            role=body.role,
            team_id=body.team_id,
            clear_department=body.clear_department,
            grants=body.grants,
        )

    return protected(request, handle)


@router.post("/employees/assign-email")
def post_assign_email(body: AssignEmailIn, request: Request):
    return protected(request, lambda conn, actor, now: assign_by_email(conn, actor, str(body.email)))


@router.post("/access/delegate")
def post_delegate(body: DelegateIn, request: Request):
    def handle(conn, actor, now):
        from app.access import delegate_action
        from app.query import get_employee

        employee = get_employee(conn, body.employee_id)
        if employee is None:
            from app.errors import AppError

            raise AppError(404, "We could not find that employee.")
        return delegate_action(conn, actor, employee, body.action)

    return protected(request, handle)


@router.get("/announcements/preview")
def announcement_preview(request: Request, audience: str = "Team", team_id: str | None = None):
    return protected(request, lambda conn, actor, now: audience_preview(conn, actor, audience, team_id))


@router.get("/announcements")
def announcements(request: Request, search: str | None = None, page: int = 1, page_size: int = 20):
    return protected(
        request,
        lambda conn, actor, now: list_announcements(conn, actor, search=search, page=page, page_size=page_size),
    )


@router.post("/announcements")
def post_announcement(body: AnnouncementIn, request: Request):
    return protected(request, lambda conn, actor, now: create_announcement(conn, actor, body))


@router.get("/dashboard")
def get_dashboard(request: Request):
    return protected(request, lambda conn, actor, now: dashboard(conn, actor, now))


@router.get("/files/{file_id}/content")
def file_content(file_id: str, exp: str, eid: str, sig: str):
    with tx(readonly=True) as conn:
        file_row, data = read_local_file(conn, file_id, eid, exp, sig)
    name = clean_name(file_row["original_name"])
    disposition = "inline" if str(file_row["content_type"]).startswith("image/") else "attachment"
    return Response(
        content=data,
        media_type=file_row["content_type"],
        headers={"Content-Disposition": f'{disposition}; filename="{name}"', "Cache-Control": "no-store"},
    )
