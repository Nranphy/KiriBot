"""内部调用方的运行身份"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class InternalIdentity:
    """区分 Manager 与实例，并标识凭据所属的单次运行"""

    kind: Literal["manager", "instance"]
    subject_id: str
    run_id: str

    @property
    def client_id(self) -> str:
        """Gateway 使用独立的实例命名空间，避免与 Manager 冲突"""
        return "manager" if self.kind == "manager" else f"instance:{self.subject_id}"
