"""Instance 子进程的启动、停止与限时命令执行"""

import asyncio
import codecs
import os
import re
import signal
import subprocess
from collections.abc import Mapping, Sequence
from contextlib import suppress
from pathlib import Path


class ProcessClient:
    """管理独立进程组，准备命令的输出追加到脱敏日志"""

    async def start(
        self,
        command: Sequence[str],
        working_directory: Path,
        environment: Mapping[str, str],
    ) -> asyncio.subprocess.Process:
        """启动常驻进程，输出继承 Manager 的标准流"""
        return await self._spawn(command, working_directory, environment, capture_output=False)

    async def run(
        self,
        command: Sequence[str],
        working_directory: Path,
        environment: Mapping[str, str],
        log_path: Path,
        timeout: float,
        *,
        sensitive_values: Sequence[str] = (),
    ) -> None:
        """限时执行命令，记录输出，并在成功、失败或取消后回收进程组"""
        process = await self._spawn(command, working_directory, environment, capture_output=True)
        try:
            async with asyncio.timeout(timeout):
                await self._record_output(process, environment, log_path, sensitive_values=sensitive_values)
                exit_code = await process.wait()
            if exit_code != 0:
                raise RuntimeError(f'命令执行失败，退出码 {exit_code}')
        finally:
            await self.stop(process)

    async def stop(
        self,
        process: asyncio.subprocess.Process,
        timeout: float = 10,
    ) -> None:
        """先请求正常退出，宽限期结束后强制清理并等待回收"""
        try:
            if process.returncode is None:
                await self._terminate(process, force=False)
                with suppress(TimeoutError):
                    await asyncio.wait_for(process.wait(), timeout)
        finally:
            # POSIX 子进程可能在主进程退出后继续存活，仍需清理其进程组。
            if process.returncode is None or os.name != 'nt':
                await self._terminate(process, force=True)
            await process.wait()

    @staticmethod
    async def _spawn(
        command: Sequence[str],
        working_directory: Path,
        environment: Mapping[str, str],
        *,
        capture_output: bool,
    ) -> asyncio.subprocess.Process:
        """创建独立进程组，按调用方式选择继承输出或合并捕获输出"""
        return await asyncio.create_subprocess_exec(
            *command,
            cwd=working_directory,
            env=environment,
            stdout=asyncio.subprocess.PIPE if capture_output else None,
            stderr=asyncio.subprocess.STDOUT if capture_output else None,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0,
            start_new_session=os.name != 'nt',
        )

    @staticmethod
    async def _terminate(process: asyncio.subprocess.Process, *, force: bool) -> None:
        """发送平台对应的退出信号，允许进程在检查后自行退出"""
        with suppress(ProcessLookupError):
            if os.name != 'nt':
                os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
            elif force:
                killer = await asyncio.create_subprocess_exec(
                    'taskkill',
                    '/PID',
                    str(process.pid),
                    '/T',
                    '/F',
                )
                await killer.wait()
            else:
                process.send_signal(signal.CTRL_BREAK_EVENT)

    @staticmethod
    async def _record_output(
        process: asyncio.subprocess.Process,
        environment: Mapping[str, str],
        log_path: Path,
        *,
        sensitive_values: Sequence[str] = (),
    ) -> None:
        """增量解码输出，保留可能跨块的敏感值，显式凭据与变量名识别共同脱敏"""
        assert process.stdout is not None
        sensitive_values = sorted(
            {
                value
                for key, value in environment.items()
                if value and re.search(r'token|secret|password|key', key, re.IGNORECASE)
            }
            | {value for value in sensitive_values if value},
            key=len,
            reverse=True,
        )
        pattern = re.compile('|'.join(re.escape(value) for value in sensitive_values)) if sensitive_values else None
        retained_length = max(map(len, sensitive_values), default=1) - 1
        decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        pending = ''
        with log_path.open('a', encoding='utf-8') as stream:
            while True:
                chunk = await process.stdout.read(8192)
                pending += decoder.decode(chunk, final=not chunk)
                safe_end = max(0, len(pending) - retained_length) if chunk else len(pending)
                output, pending = _redact_prefix(pending, safe_end, pattern)
                stream.write(output)
                stream.flush()
                if not chunk:
                    break


def _redact_prefix(text: str, safe_end: int, pattern: re.Pattern[str] | None) -> tuple[str, str]:
    """返回可写入的脱敏前缀和待续文本，完整敏感值不会被切断"""
    if pattern is None:
        return text[:safe_end], text[safe_end:]
    for match in pattern.finditer(text):
        if match.start() >= safe_end:
            break
        if match.end() > safe_end:
            safe_end = match.start()
            break
    return pattern.sub('[REDACTED]', text[:safe_end]), text[safe_end:]
