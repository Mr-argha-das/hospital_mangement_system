"""Auth routes: OTP login, password login, me, update-password, logout,
delete-account, admin block/unblock, permissions.

NOTE: MongoEngine synchronous hai — isliye saare DB-heavy endpoints plain
`def` hain (FastAPI unhe threadpool mein chalata hai, rule 6).
Har API error: {"detail": "..."} + sahi HTTP code (rule 7).
"""
from datetime import timedelta

from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException

from app.core.config import settings
from app.core.dependencies import get_current_user, require_permission
from app.core.permissions import ADMIN_MODULES, has_permission, is_super_admin
from app.core.security import (
    create_access_token,
    get_effective_otp,
    hash_password,
    verify_password,
)
from app.models.user import Role, User, utcnow
from app.schemas.auth import (
    LoginPasswordRequest,
    MessageResponse,
    PermissionsOut,
    ResetPasswordRequest,
    SendOtpRequest,
    TokenResponse,
    UpdatePasswordRequest,
    UserOut,
    VerifyOtpRequest,
)
from app.services.sms import send_otp_sms

router = APIRouter(prefix="/auth", tags=["auth"])


def _get_user_by_phone(phone: str) -> User | None:
    # Phone pehle se schema mein normalise ho chuka — lookup normalised se
    return User.objects(phone=phone).first()


def _issue_token(user: User) -> TokenResponse:
    user.last_login = utcnow()
    user.save()
    return TokenResponse(
        access_token=create_access_token(user),
        user=UserOut.from_user(user),
    )


def _find_user_or_404(user_id: str) -> User:
    try:
        user = User.objects(id=user_id).first()
    except InvalidId:
        user = None
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


# ---------------------------------------------------------------- OTP
@router.post("/send-otp", response_model=MessageResponse)
def send_otp(payload: SendOtpRequest) -> MessageResponse:
    user = _get_user_by_phone(payload.phone)
    if user is None:
        raise HTTPException(status_code=404, detail="No account found for this phone number")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is blocked. Contact admin.")

    otp = get_effective_otp(payload.phone)
    user.otp_code = hash_password(otp)  # OTP bhi hash karke store (rule 2 ka spirit)
    user.otp_expires = utcnow() + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
    user.save()
    send_otp_sms(payload.phone, otp)  # Phase-1 stub; provider Phase 4 mein
    # OTP response mein kabhi nahi — test phones ko env wala TEST_OTP pata hai
    return MessageResponse(detail="OTP sent successfully")


@router.post("/verify-otp", response_model=TokenResponse)
def verify_otp(payload: VerifyOtpRequest) -> TokenResponse:
    user = _get_user_by_phone(payload.phone)
    if user is None:
        raise HTTPException(status_code=404, detail="No account found for this phone number")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is blocked. Contact admin.")
    if not user.otp_code or not user.otp_expires or user.otp_expires < utcnow():
        raise HTTPException(status_code=400, detail="OTP expired or invalid")
    if not verify_password(payload.otp, user.otp_code):
        raise HTTPException(status_code=400, detail="OTP expired or invalid")

    user.otp_code = None  # ek-baar-use
    user.otp_expires = None
    return _issue_token(user)


# ---------------------------------------------------------------- password reset
@router.post("/reset-password", response_model=TokenResponse)
def reset_password(payload: ResetPasswordRequest) -> TokenResponse:
    """Reset password after validating the one-time phone OTP."""
    user = _get_user_by_phone(payload.phone)
    if user is None:
        raise HTTPException(status_code=404, detail="No account found for this phone number")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is blocked. Contact admin.")
    if not user.otp_code or not user.otp_expires or user.otp_expires < utcnow():
        raise HTTPException(status_code=400, detail="OTP expired or invalid")
    if not verify_password(payload.otp, user.otp_code):
        raise HTTPException(status_code=400, detail="OTP expired or invalid")

    user.password_hash = hash_password(payload.new_password)
    user.otp_code = None
    user.otp_expires = None
    user.bump_token_version()
    return _issue_token(user)


# ---------------------------------------------------------------- password login
@router.post("/login-password", response_model=TokenResponse)
def login_password(payload: LoginPasswordRequest) -> TokenResponse:
    user = _get_user_by_phone(payload.phone)
    # Unknown phone aur wrong password ka same message (enumeration nahi)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid phone or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is blocked. Contact admin.")
    return _issue_token(user)


# ---------------------------------------------------------------- session
@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.from_user(user)


@router.get("/permissions", response_model=PermissionsOut)
def my_permissions(user: User = Depends(get_current_user)) -> PermissionsOut:
    if user.role != Role.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    allowed = [m for m in ADMIN_MODULES if has_permission(user, m)]
    return PermissionsOut(
        role=user.role,
        super_admin=is_super_admin(user),
        modules=ADMIN_MODULES,
        allowed=allowed,
    )


@router.post("/update-password", response_model=TokenResponse)
def update_password(
    payload: UpdatePasswordRequest,
    user: User = Depends(get_current_user),
) -> TokenResponse:
    # Rule 2: comparison hamesha hash ke against
    if user.password_hash and not verify_password(payload.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Old password is incorrect")

    user.password_hash = hash_password(payload.new_password)
    user.bump_token_version()  # saare purane tokens mar jate hain (rule 3)
    # Naya token naye tv ke saath milta hai — app usse save karke chalta rehta hai
    return _issue_token(user)


@router.post("/logout", response_model=MessageResponse)
def logout(user: User = Depends(get_current_user)) -> MessageResponse:
    user.bump_token_version()  # logout-everywhere (kill-switch)
    user.otp_code = None
    user.otp_expires = None
    user.save()
    return MessageResponse(detail="Logged out from all sessions")


@router.post("/delete-account", response_model=MessageResponse)
def delete_account(user: User = Depends(get_current_user)) -> MessageResponse:
    user.is_active = False  # soft delete
    user.deleted_at = utcnow()
    user.otp_code = None
    user.otp_expires = None
    user.bump_token_version()
    user.save()
    return MessageResponse(detail="Account deleted")


# ---------------------------------------------------------------- admin block/unblock
@router.post("/admin/users/{user_id}/block", response_model=MessageResponse)
def block_user(
    user_id: str,
    admin: User = Depends(require_permission("users")),
) -> MessageResponse:
    target = _find_user_or_404(user_id)
    if str(target.id) == str(admin.id):
        raise HTTPException(status_code=400, detail="You cannot block yourself")
    target.is_active = False
    target.bump_token_version()  # uske saare live tokens die
    target.save()
    return MessageResponse(detail="User blocked")


@router.post("/admin/users/{user_id}/unblock", response_model=MessageResponse)
def unblock_user(
    user_id: str,
    admin: User = Depends(require_permission("users")),
) -> MessageResponse:
    # Note: token_version wapas nahi hota — user naya login karega (safe default)
    target = _find_user_or_404(user_id)
    target.is_active = True
    target.save()
    return MessageResponse(detail="User unblocked")
