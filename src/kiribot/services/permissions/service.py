"""配置与数据库共同驱动的权限服务"""

import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kiribot.clients.database import (
    GroupTable,
    IdentityTable,
    UserPermissionTable,
    UserTable,
)
from kiribot.models.permissions import (
    IdentityPermissions,
    PermissionIdentityConfig,
    PermissionRecord,
    PermissionsConfig,
    PermissionType,
)
from kiribot.models.users import ChatPlatform


class UserNotFoundError(LookupError):
    """目标用户不存在"""


class GroupNotFoundError(LookupError):
    """至少一个目标群聊不存在"""


class InvalidPermissionScopeError(ValueError):
    """权限群聊范围为空或格式无效"""


class PermissionDeniedError(PermissionError):
    """当前平台身份不具备要求的权限"""


class PermissionService:
    """计算配置和数据库共同作用后的用户权限"""

    _priority = (
        PermissionType.BANNED,
        PermissionType.SUPERADMIN,
        PermissionType.ADMIN,
        PermissionType.USER,
    )

    def __init__(
        self,
        config: PermissionsConfig | None = None,
        config_path: Path | None = None,
    ) -> None:
        self.config = self._load_config(config_path) if config_path is not None else (config or PermissionsConfig())
        self.superadmins = self._identity_keys(self.config.superadmins)
        self.blacklist = self._identity_keys(self.config.blacklist)

    @staticmethod
    def _load_config(path: Path) -> PermissionsConfig:
        """创建缺失的默认文件并解析配置，错误包含路径及字段位置"""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open('x', encoding='utf-8') as stream:
                    json.dump({}, stream)
            except FileExistsError:
                pass
            content = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as error:
            raise ValueError(f'无法读取或创建配置 {path}：{error}') from error
        try:
            return PermissionsConfig.model_validate_json(content)
        except ValidationError as error:
            details = '; '.join(
                f'{".".join(map(str, item["loc"])) or "$"}: {item["type"]}'
                for item in error.errors(include_input=False, include_context=False)
            )
            raise ValueError(f'配置 {path} 格式错误：{details}') from None

    @classmethod
    def from_config_file(
        cls,
        path: Path,
    ) -> PermissionService:
        return cls(config_path=path)

    async def start(self) -> None:
        """参与统一启动流程，当前无需打开额外运行资源"""

    async def close(self) -> None:
        """参与统一关闭流程，当前无需释放额外运行资源"""

    async def get_active_permissions(
        self,
        session: AsyncSession,
        user_id: int,
        group_id: int | None = None,
        at: datetime | None = None,
    ) -> set[PermissionType]:
        """返回指定时间和群聊上下文中生效的权限集合"""
        now = self._to_database_time(at if at is not None else datetime.now(UTC))
        if await session.get(UserTable, user_id) is None:
            raise UserNotFoundError('用户不存在')
        identity_rows = await session.scalars(select(IdentityTable).where(IdentityTable.user_id == user_id))
        identities = {(identity.platform, identity.open_user_id) for identity in identity_rows}
        if identities & self.blacklist:
            return {PermissionType.BANNED}
        if identities & self.superadmins:
            return {PermissionType.SUPERADMIN}

        permission_rows = await session.scalars(
            select(UserPermissionTable).where(UserPermissionTable.user_id == user_id)
        )
        active = {row.permission_type for row in permission_rows if self._is_active(row, group_id, now)}
        return active or {PermissionType.USER}

    async def get_effective_permission(
        self,
        session: AsyncSession,
        user_id: int,
        group_id: int | None = None,
        at: datetime | None = None,
    ) -> PermissionType:
        """按固定优先级返回当前上下文的最终权限"""
        active = await self.get_active_permissions(session, user_id, group_id, at)
        return next(permission for permission in self._priority if permission in active)

    async def get_identity_permission(
        self,
        session: AsyncSession,
        platform: ChatPlatform,
        open_user_id: str,
        open_group_id: str | None = None,
        open_channel_id: str | None = None,
        at: datetime | None = None,
    ) -> PermissionType:
        """按平台身份查询权限，配置身份无需等待自动记录落库"""
        identity_key = (platform.value, open_user_id)
        if identity_key in self.blacklist:
            return PermissionType.BANNED

        identity = await session.get(IdentityTable, identity_key)
        if identity is None:
            return PermissionType.SUPERADMIN if identity_key in self.superadmins else PermissionType.USER
        group_id = None
        if open_group_id is not None:
            group_id = await session.scalar(
                select(GroupTable.id).where(
                    GroupTable.platform == platform.value,
                    GroupTable.open_group_id == open_group_id,
                    GroupTable.open_channel_id == open_channel_id,
                )
            )
        return await self.get_effective_permission(session, identity.user_id, group_id, at)

    async def require_superadmin(
        self,
        session: AsyncSession,
        platform: ChatPlatform,
        open_user_id: str,
        open_group_id: str | None = None,
        open_channel_id: str | None = None,
        at: datetime | None = None,
    ) -> None:
        """要求平台身份在当前上下文中的最终权限为 SUPERADMIN"""
        permission = await self.get_identity_permission(
            session,
            platform,
            open_user_id,
            open_group_id,
            open_channel_id,
            at,
        )
        if permission is not PermissionType.SUPERADMIN:
            raise PermissionDeniedError('需要 SUPERADMIN 权限')

    async def list_identity_permissions(
        self,
        session: AsyncSession,
        platform: ChatPlatform,
        open_user_id: str,
    ) -> IdentityPermissions:
        """返回平台身份的配置结果和全部数据库权限记录"""
        identity_key = (platform.value, open_user_id)
        identity = await session.get(IdentityTable, identity_key)
        if identity is None:
            if identity_key not in self.superadmins | self.blacklist:
                raise UserNotFoundError('用户身份不存在')
            permission_rows = []
        else:
            permission_rows = list(
                await session.scalars(
                    select(UserPermissionTable).where(UserPermissionTable.user_id == identity.user_id)
                )
            )
        permissions = [
            self._record_from_row(row)
            for row in sorted(
                permission_rows,
                key=lambda row: self._priority.index(row.permission_type),
            )
        ]
        return IdentityPermissions(
            platform=platform,
            open_user_id=open_user_id,
            user_id=identity.user_id if identity is not None else None,
            global_permission=await self.get_identity_permission(
                session,
                platform,
                open_user_id,
            ),
            permissions=permissions,
        )

    async def grant_identity(
        self,
        session: AsyncSession,
        platform: ChatPlatform,
        open_user_id: str,
        permission_type: PermissionType,
        group_ids: set[int] | None = None,
        expired_at: datetime | None = None,
    ) -> PermissionRecord:
        """按平台身份新增或覆盖数据库权限"""
        user_id = await self._get_identity_user_id(session, platform, open_user_id)
        return await self.grant(
            session,
            user_id,
            permission_type,
            group_ids,
            expired_at,
        )

    async def revoke_identity(
        self,
        session: AsyncSession,
        platform: ChatPlatform,
        open_user_id: str,
        permission_type: PermissionType,
    ) -> bool:
        """按平台身份撤销数据库权限"""
        user_id = await self._get_identity_user_id(session, platform, open_user_id)
        return await self.revoke(session, user_id, permission_type)

    async def grant(
        self,
        session: AsyncSession,
        user_id: int,
        permission_type: PermissionType,
        group_ids: set[int] | None = None,
        expired_at: datetime | None = None,
    ) -> PermissionRecord:
        """新增或覆盖用户的同类型权限"""
        normalized_group_ids = self._normalize_group_ids(group_ids)
        normalized_expired_at = (
            self._to_database_time(expired_at) if expired_at is not None else None
        )
        now = self._to_database_time(datetime.now(UTC))
        if await session.get(UserTable, user_id) is None:
            raise UserNotFoundError('用户不存在')
        if normalized_group_ids is not None:
            existing_group_ids = set(
                await session.scalars(select(GroupTable.id).where(GroupTable.id.in_(normalized_group_ids)))
            )
            if existing_group_ids != normalized_group_ids:
                raise GroupNotFoundError('至少一个群聊不存在')
        row = await session.get(
            UserPermissionTable,
            (user_id, permission_type),
        )
        serialized_group_ids = self._serialize_group_ids(normalized_group_ids)
        if row is None:
            row = UserPermissionTable(
                user_id=user_id,
                permission_type=permission_type,
                group_ids=serialized_group_ids,
                expired_at=normalized_expired_at,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
        else:
            row.group_ids = serialized_group_ids
            row.expired_at = normalized_expired_at
            row.updated_at = now
        await session.flush()
        return PermissionRecord(
            user_id=user_id,
            permission_type=permission_type,
            group_ids=(
                frozenset(normalized_group_ids)
                if normalized_group_ids is not None
                else None
            ),
            expired_at=normalized_expired_at,
        )

    async def revoke(
        self,
        session: AsyncSession,
        user_id: int,
        permission_type: PermissionType,
    ) -> bool:
        """删除指定类型权限，不存在时返回 False"""
        row = await session.get(
            UserPermissionTable,
            (user_id, permission_type),
        )
        if row is None:
            return False
        await session.delete(row)
        await session.flush()
        return True

    async def _get_identity_user_id(
        self,
        session: AsyncSession,
        platform: ChatPlatform,
        open_user_id: str,
    ) -> int:
        identity = await session.get(
            IdentityTable,
            (platform.value, open_user_id),
        )
        if identity is None:
            raise UserNotFoundError('用户身份不存在')
        return identity.user_id

    @classmethod
    def _record_from_row(cls, row: UserPermissionTable) -> PermissionRecord:
        return PermissionRecord(
            user_id=row.user_id,
            permission_type=row.permission_type,
            group_ids=(frozenset(cls._parse_group_ids(row.group_ids)) if row.group_ids is not None else None),
            expired_at=row.expired_at,
        )

    @staticmethod
    def _identity_keys(
        identities: list[PermissionIdentityConfig],
    ) -> set[tuple[str, str]]:
        return {
            (identity.platform.value, identity.open_user_id)
            for identity in identities
        }

    @staticmethod
    def _normalize_group_ids(group_ids: set[int] | None) -> set[int] | None:
        if group_ids is None:
            return None
        if not group_ids or any(group_id <= 0 for group_id in group_ids):
            raise InvalidPermissionScopeError('群聊范围必须包含有效的内部群聊 ID')
        return set(group_ids)

    @staticmethod
    def _serialize_group_ids(group_ids: set[int] | None) -> str | None:
        if group_ids is None:
            return None
        return ','.join(str(group_id) for group_id in sorted(group_ids))

    @staticmethod
    def _parse_group_ids(group_ids: str) -> set[int]:
        return {int(group_id) for group_id in group_ids.split(',')}

    @classmethod
    def _is_active(
        cls,
        row: UserPermissionTable,
        group_id: int | None,
        now: datetime,
    ) -> bool:
        if row.expired_at is not None and now >= row.expired_at:
            return False
        if row.group_ids is None:
            return True
        return group_id is not None and group_id in cls._parse_group_ids(row.group_ids)

    @staticmethod
    def _to_database_time(value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError('时间必须包含时区')
        return value.astimezone(UTC).replace(tzinfo=None)
