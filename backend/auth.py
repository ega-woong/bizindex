"""
인증/권한 모듈 — users 시트 기반 회원가입·로그인 + JWT

등급 체계 (추후 세분화 예정):
  master : 최초 가입자 (서비스 소유자). 관리자 임명/해제 가능
  admin  : 마스터가 임명
  member : 나머지 전체 (기본값)

가입은 @ega.co.kr 이메일만 허용.
main.py에서 configure()로 Sheets 클라이언트를 주입받고, router를 include해서 사용.
"""
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
import gspread
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

ALLOWED_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@ega\.co\.kr$", re.IGNORECASE)
TOKEN_TTL_DAYS = 7
ROLE_LABELS = {"master": "마스터", "admin": "관리자", "member": "팀원"}

USERS_TAB = "users"
USERS_HEADERS = ["email", "name", "password_hash", "role", "created_at"]


# ── JWT 시크릿: 환경변수 우선, 없으면 로컬 파일에 생성·보관 ──────────────────
def _load_secret() -> str:
    env = os.environ.get("JWT_SECRET")
    if env:
        return env
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".jwt_secret")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    s = secrets.token_hex(32)
    with open(path, "w") as f:
        f.write(s)
    return s


JWT_SECRET = _load_secret()

# main.py가 주입
_get_client = None
_sheets_id = None


def configure(get_client, sheets_id: str):
    global _get_client, _sheets_id
    _get_client = get_client
    _sheets_id = sheets_id


# ── users 시트 ────────────────────────────────────────────────────────────────
def _users_ws():
    ss = _get_client().open_by_key(_sheets_id)
    try:
        return ss.worksheet(USERS_TAB)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(USERS_TAB, rows=100, cols=len(USERS_HEADERS))
        ws.append_row(USERS_HEADERS)
        return ws


def _load_users(ws=None) -> list[dict]:
    ws = ws or _users_ws()
    return ws.get_all_records()


def _find_user(users: list[dict], email: str) -> dict | None:
    email = email.strip().lower()
    for u in users:
        if str(u.get("email", "")).strip().lower() == email:
            return u
    return None


# ── 토큰 ─────────────────────────────────────────────────────────────────────
def issue_token(user: dict) -> str:
    payload = {
        "email": str(user["email"]).lower(),
        "name": user.get("name", ""),
        "role": user.get("role", "member"),
        "exp": datetime.now(timezone.utc) + timedelta(days=TOKEN_TTL_DAYS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def verify_token(token: str) -> dict | None:
    """유효하면 payload(email/name/role), 아니면 None."""
    if not token:
        return None
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None


def _public(user: dict) -> dict:
    return {
        "email": str(user.get("email", "")).lower(),
        "name": user.get("name", ""),
        "role": user.get("role", "member"),
        "role_label": ROLE_LABELS.get(user.get("role", "member"), "팀원"),
        "created_at": user.get("created_at", ""),
    }


# ── 엔드포인트 ────────────────────────────────────────────────────────────────
router = APIRouter(prefix="/api/auth")


class SignupBody(BaseModel):
    email: str
    name: str
    password: str


class LoginBody(BaseModel):
    email: str
    password: str


class RoleBody(BaseModel):
    email: str
    role: str  # admin | member


@router.post("/signup")
def signup(body: SignupBody):
    email = body.email.strip().lower()
    name = body.name.strip()
    if not ALLOWED_EMAIL.match(email):
        raise HTTPException(400, "@ega.co.kr 이메일로만 가입할 수 있습니다")
    if not name:
        raise HTTPException(400, "이름을 입력해주세요")
    if len(body.password) < 8:
        raise HTTPException(400, "비밀번호는 8자 이상이어야 합니다")

    ws = _users_ws()
    users = _load_users(ws)
    if _find_user(users, email):
        raise HTTPException(409, "이미 가입된 이메일입니다")

    role = "master" if not users else "member"  # 최초 가입자 = 마스터
    pw_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()
    ws.append_row([email, name, pw_hash, role,
                   datetime.now().strftime("%Y-%m-%d %H:%M:%S")])

    user = {"email": email, "name": name, "role": role}
    return {"token": issue_token(user), "user": _public(user)}


@router.post("/login")
def login(body: LoginBody):
    users = _load_users()
    user = _find_user(users, body.email)
    if not user or not bcrypt.checkpw(body.password.encode(),
                                      str(user.get("password_hash", "")).encode()):
        raise HTTPException(401, "이메일 또는 비밀번호가 올바르지 않습니다")
    return {"token": issue_token(user), "user": _public(user)}


@router.get("/me")
def me(request: Request):
    """토큰의 사용자 정보를 시트 기준 최신 등급으로 갱신해서 반환."""
    payload = request.state.user
    user = _find_user(_load_users(), payload["email"])
    if not user:
        raise HTTPException(401, "존재하지 않는 계정입니다")
    return {"user": _public(user), "token": issue_token(user)}


@router.get("/users")
def list_users(request: Request):
    if request.state.user.get("role") != "master":
        raise HTTPException(403, "마스터만 접근할 수 있습니다")
    return {"users": [_public(u) for u in _load_users()]}


@router.post("/role")
def set_role(body: RoleBody, request: Request):
    if request.state.user.get("role") != "master":
        raise HTTPException(403, "마스터만 등급을 변경할 수 있습니다")
    if body.role not in ("admin", "member"):
        raise HTTPException(400, "등급은 admin 또는 member만 가능합니다")

    email = body.email.strip().lower()
    ws = _users_ws()
    users = _load_users(ws)
    target = _find_user(users, email)
    if not target:
        raise HTTPException(404, "해당 이메일의 회원이 없습니다")
    if target.get("role") == "master":
        raise HTTPException(400, "마스터의 등급은 변경할 수 없습니다")

    row_idx = users.index(target) + 2  # 헤더 1행 + 1-indexed
    col_idx = USERS_HEADERS.index("role") + 1
    ws.update_cell(row_idx, col_idx, body.role)
    return {"ok": True, "user": _public({**target, "role": body.role})}
