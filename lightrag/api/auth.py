import os
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, status
from pydantic import BaseModel

from ..utils import logger
from .config import DEFAULT_TOKEN_SECRET, global_args
from .db.users_db import UsersRepo
from .passwords import verify_password

# use the .env that is inside the current folder
# allows to use different .env file for each lightrag instance
# the OS environment variables take precedence over the .env file
load_dotenv(dotenv_path=".env", override=False)


class TokenPayload(BaseModel):
    sub: str  # Username
    exp: datetime  # Expiration time
    role: str = "user"  # User role, default is regular user
    metadata: dict = {}  # Additional metadata


class AuthHandler:
    def __init__(self):
        auth_accounts = global_args.auth_accounts
        self.secret = global_args.token_secret
        bootstrap_username = os.getenv("BOOTSTRAP_ADMIN_USERNAME", "").strip()
        bootstrap_password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
        if not self.secret:
            if auth_accounts or bootstrap_username or bootstrap_password:
                raise ValueError(
                    "TOKEN_SECRET must be explicitly set to a non-default value when authentication is configured."
                )
            self.secret = DEFAULT_TOKEN_SECRET
            logger.warning(
                "TOKEN_SECRET not set and AUTH_ACCOUNTS is not configured. "
                "Falling back to the default guest-mode JWT secret. "
            )
        algorithm = global_args.jwt_algorithm
        if not algorithm or algorithm.lower() == "none":
            raise ValueError(
                "JWT_ALGORITHM must be set to a secure algorithm (e.g. HS256). "
                "The 'none' algorithm is not permitted."
            )
        self.algorithm = algorithm
        self.expire_hours = global_args.token_expire_hours
        self.guest_expire_hours = global_args.guest_token_expire_hours
        self.refresh_token_expire_days = int(
            os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30")
        )
        self.accounts = {}
        invalid_accounts = []
        if auth_accounts:
            for account in auth_accounts.split(","):
                try:
                    username, password = account.split(":", 1)
                    if not username or not password:
                        raise ValueError
                    self.accounts[username] = password
                except ValueError:
                    invalid_accounts.append(account)
        if invalid_accounts:
            invalid_entries = ", ".join(invalid_accounts)
            logger.error(f"Invalid account format in AUTH_ACCOUNTS: {invalid_entries}")
            raise ValueError(
                "AUTH_ACCOUNTS must use comma-separated user:password pairs."
            )
        self.users = UsersRepo.from_runtime(getattr(global_args, "working_dir", None))
        if bootstrap_username or bootstrap_password:
            if not bootstrap_username or not bootstrap_password:
                raise ValueError(
                    "BOOTSTRAP_ADMIN_USERNAME and BOOTSTRAP_ADMIN_PASSWORD must both be set."
                )
            bootstrapped = self.users.bootstrap_admin(
                bootstrap_username, bootstrap_password
            )
            if bootstrapped is not None:
                logger.info(f"Bootstrapped initial admin user: {bootstrap_username}")
        if self.accounts:
            migrated = self.users.migrate_legacy_accounts(self.accounts)
            if migrated:
                logger.info(f"Migrated {migrated} AUTH_ACCOUNTS user(s) to auth DB")
        self._refresh_auth_configured_cache()

    def _refresh_auth_configured_cache(self) -> None:
        # Keep ``accounts`` as the legacy compatibility signal used by older
        # routes/tests while the real source of truth is now UsersRepo.
        if self.users.has_active_users():
            self.accounts = {
                user.username: user.password_hash
                for username in self.users.list_usernames()
                if (user := self.users.get_user_by_username(username)) is not None
            }

    def is_auth_configured(self) -> bool:
        return self.users.has_active_users()

    def verify_password(self, username: str, plain_password: str) -> bool:
        """
        Verify password for a user. Supports explicit bcrypt values and plaintext.

        Args:
            username: Username to verify
            plain_password: Plaintext password to check

        Returns:
            bool: True if password is correct, False otherwise
        """
        stored_password = self.accounts.get(username)
        user = self.users.get_user_by_username(username)
        if stored_password is not None and (
            user is None or stored_password != user.password_hash
        ):
            return verify_password(plain_password, stored_password)

        if user is not None:
            if not user.is_active:
                return False
            return verify_password(plain_password, user.password_hash)

        if stored_password is None:
            return False

        return verify_password(plain_password, stored_password)

    def get_user(self, username: str):
        return self.users.get_user_by_username(username)

    def create_token(
        self,
        username: str,
        role: str = "user",
        custom_expire_hours: int = None,
        metadata: dict = None,
    ) -> str:
        """
        Create JWT token

        Args:
            username: Username
            role: User role, default is "user", guest is "guest"
            custom_expire_hours: Custom expiration time (hours), if None use default value
            metadata: Additional metadata

        Returns:
            str: Encoded JWT token
        """
        # Choose default expiration time based on role
        if custom_expire_hours is None:
            if role == "guest":
                expire_hours = self.guest_expire_hours
            else:
                expire_hours = self.expire_hours
        else:
            expire_hours = custom_expire_hours

        expire = datetime.now(timezone.utc) + timedelta(hours=expire_hours)

        # Create payload
        payload = TokenPayload(
            sub=username, exp=expire, role=role, metadata=metadata or {}
        )

        return jwt.encode(payload.model_dump(), self.secret, algorithm=self.algorithm)

    def create_refresh_token(
        self, user_id: int, device_label: str = ""
    ) -> tuple[str, int]:
        raw_token, record = self.users.create_refresh_token(
            user_id,
            device_label,
            expires_in_days=self.refresh_token_expire_days,
        )
        return raw_token, record.id

    def rotate_refresh_token(
        self, refresh_token: str, device_label: str = ""
    ) -> tuple[str, str, int, str, str]:
        try:
            new_refresh, record, user = self.users.rotate_refresh_token(
                refresh_token, device_label
            )
        except ValueError as exc:
            detail = (
                "Refresh token reuse detected. Session revoked."
                if str(exc) == "refresh_token_reuse_detected"
                else "Invalid refresh token"
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=detail
            ) from exc
        access = self.create_token(
            username=user.username,
            role=user.role,
            metadata={"auth_mode": "enabled", "user_id": user.id},
        )
        return access, new_refresh, record.id, user.username, user.role

    def validate_token(self, token: str) -> dict:
        """
        Validate JWT token

        Args:
            token: JWT token

        Returns:
            dict: Dictionary containing user information

        Raises:
            HTTPException: If token is invalid or expired
        """
        try:
            # Explicitly exclude 'none' to prevent algorithm confusion attacks
            allowed_algorithms = [self.algorithm]
            if "none" in (a.lower() for a in allowed_algorithms):
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Insecure JWT algorithm configuration",
                )
            payload = jwt.decode(token, self.secret, algorithms=allowed_algorithms)
            expire_timestamp = payload["exp"]
            expire_time = datetime.fromtimestamp(expire_timestamp, timezone.utc)

            if datetime.now(timezone.utc) > expire_time:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired"
                )

            # Return complete payload instead of just username
            return {
                "username": payload["sub"],
                "role": payload.get("role", "user"),
                "metadata": payload.get("metadata", {}),
                "exp": expire_time,
            }
        except jwt.PyJWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
            )


auth_handler = AuthHandler()
