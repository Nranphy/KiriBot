"""进程组清理与分块日志的边界行为"""

import asyncio
import os
import re
import signal
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, Mock

import pytest

from kiribot.clients.process import ProcessClient


@pytest.mark.asyncio
@pytest.mark.skipif(os.name == "nt", reason="POSIX 进程组")
async def test_stop_cleans_group_when_parent_already_exited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = Mock(spec=asyncio.subprocess.Process)
    process.pid = 12345
    process.returncode = 0
    process.wait = AsyncMock(return_value=0)
    kill_group = Mock(side_effect=ProcessLookupError)
    monkeypatch.setattr(os, "killpg", kill_group)

    await ProcessClient().stop(process)

    kill_group.assert_called_once_with(12345, signal.SIGKILL)
    process.wait.assert_awaited_once()


@pytest.mark.parametrize("chunk_size", [1, 3, 7, 8192])
@pytest.mark.parametrize(
    "secrets", [[], ["abcabc", "abc"], ["你好-token", "token", ".*"]]
)
@pytest.mark.asyncio
async def test_log_redaction_handles_stream_boundaries(
    tmp_path: Path,
    chunk_size: int,
    secrets: list[str],
) -> None:
    text = "前缀abcabcabc你好-token.*你好-token结尾"
    encoded = text.encode()
    chunks = [
        encoded[offset : offset + chunk_size]
        for offset in range(0, len(encoded), chunk_size)
    ]
    process = Mock(spec=asyncio.subprocess.Process)
    process.stdout = Mock()
    process.stdout.read = AsyncMock(side_effect=[*chunks, b""])
    environment = {f"SECRET_{index}": value for index, value in enumerate(secrets)}
    log = tmp_path / "process.log"

    await ProcessClient._record_output(
        cast(asyncio.subprocess.Process, process), environment, log
    )

    expected = text
    if secrets:
        pattern = "|".join(
            re.escape(value) for value in sorted(secrets, key=len, reverse=True)
        )
        expected = re.sub(pattern, "[REDACTED]", text)
    assert log.read_text() == expected


@pytest.mark.parametrize("chunk_size", [1, 5, 8192])
@pytest.mark.asyncio
async def test_explicit_credential_redacted_with_arbitrary_environment_name(
    tmp_path: Path, chunk_size: int
) -> None:
    token = "test-instance-credential"
    encoded = f"AUTH=Bearer {token}\n".encode()
    process = Mock(spec=asyncio.subprocess.Process)
    process.stdout = Mock()
    process.stdout.read = AsyncMock(
        side_effect=[
            *[encoded[i : i + chunk_size] for i in range(0, len(encoded), chunk_size)],
            b"",
        ]
    )
    log = tmp_path / "explicit.log"
    await ProcessClient._record_output(
        cast(asyncio.subprocess.Process, process),
        {"AUTH": f"Bearer {token}"},
        log,
        sensitive_values=(token,),
    )
    assert log.read_text() == "AUTH=Bearer [REDACTED]\n"
