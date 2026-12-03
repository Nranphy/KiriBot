"""验证浏览器缺失提示与安装后的重新检查"""

from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from playwright.async_api import Error

from kiribot.infra import playwright as rendering


@pytest.mark.asyncio
async def test_missing_browser_warns_and_render_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    warning = Mock()
    monkeypatch.setattr(rendering.logger, "warning", warning)
    await rendering.check_playwright(10)
    warning.assert_called_once()
    with pytest.raises(RuntimeError, match="未安装.*playwright install chromium"):
        await rendering.screenshot_html("<p>hello</p>")


@pytest.mark.asyncio
async def test_shell_installation_is_rechecked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "chromium_headless_shell-1243"
    process = AsyncMock()
    process.returncode = 0
    process.communicate.return_value = (
        f"Chrome Headless Shell\n  Install location: {directory}\n"
        "FFmpeg\n  Install location: /unused/ffmpeg\n".encode(),
        b"",
    )
    monkeypatch.setattr(
        rendering.asyncio, "create_subprocess_exec", AsyncMock(return_value=process)
    )
    with pytest.raises(RuntimeError, match="未安装"):
        await rendering._check_chromium()
    directory.mkdir()
    (directory / "chrome-headless-shell").touch()
    await rendering._check_chromium()


@pytest.mark.asyncio
async def test_render_success_and_launch_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rendering, "_check_chromium", AsyncMock())
    context = AsyncMock()
    browser = AsyncMock()
    page = AsyncMock()
    page.screenshot.return_value = b"png"
    browser.new_page.return_value = page
    launch = context.__aenter__.return_value.chromium.launch
    launch.return_value = browser
    monkeypatch.setattr(rendering, "async_playwright", Mock(return_value=context))

    assert await rendering.screenshot_html("<p>hello</p>") == b"png"
    browser.close.assert_awaited_once()
    launch.side_effect = Error("missing shared library")
    with pytest.raises(
        RuntimeError, match="install-deps.*missing shared library"
    ) as error:
        await rendering.screenshot_html("<p>hello</p>")
    assert isinstance(error.value.__cause__, Error)
