from app.modules.auth.models import User, UserRole
from app.modules.auth.repository import UserRepository
from app.modules.auth.schemas import (
    CitizenRegisterInput,
    CitizenRegisterOutput,
    LoginInput,
    LoginOutput,
)
from app.modules.auth.security import (
    create_access_token, hash_password, is_legacy_password_hash, verify_password,
)


class EmailAlreadyRegisteredError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class InvalidRoleError(Exception):
    def __init__(self, expected_role: UserRole):
        self.expected_role = expected_role


class AuthService:
    def __init__(self, users: UserRepository):
        self._users = users

    def register_citizen(
        self, payload: CitizenRegisterInput
    ) -> CitizenRegisterOutput:
        normalized_email = str(payload.email).strip().lower()
        if self._users.find_by_email(normalized_email):
            raise EmailAlreadyRegisteredError

        user = self._users.save(
            User(
                full_name=payload.full_name,
                email=normalized_email,
                password_hash=hash_password(payload.password),
                role=UserRole.CIUDADANO,
                zone_sector=payload.zone_sector,
            )
        )
        return CitizenRegisterOutput(
            id=user.id,
            full_name=user.full_name,
            role=UserRole(user.role),
            sector=user.zone_sector,
        )

    def login(self, payload: LoginInput) -> LoginOutput:
        normalized_email = str(payload.email).strip().lower()
        user = self._users.find_by_email(normalized_email)
        if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
            raise InvalidCredentialsError

        user_role = UserRole(user.role)
        if user_role != payload.expected_role:
            raise InvalidRoleError(payload.expected_role)

        # Actualizar hashes heredados solo después de autenticar correctamente.
        if is_legacy_password_hash(user.password_hash):
            user.password_hash = hash_password(payload.password)
            user = self._users.save(user)

        return LoginOutput(
            user_id=user.id,
            full_name=user.full_name,
            role=user_role,
            eco_points=user.eco_points_balance,
            zone_sector=user.zone_sector,
            access_token=create_access_token(user.id, user_role.value, user.email),
            token_type="bearer",
        )
