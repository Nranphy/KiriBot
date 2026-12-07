"""验证浏览器缺失提示与安装后的重新检查"""

from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from playwright.async_api import Error
from pydantic import ValidationError

from kiribot.infra import playwright as rendering
from kiribot.infra.config import Settings


@pytest.mark.asyncio
async def test_missing_browser_warns_and_render_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    warning = Mock()
    monkeypatch.setattr(rendering.logger, "warning", warning)
    await rendering.check_playwright()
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
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KIRIBOT_PLAYWRIGHT_TIMEOUT", "12.5")
    monkeypatch.delenv("KIRIBOT_PLAYWRIGHT_WIDTH", raising=False)
    monkeypatch.delenv("KIRIBOT_PLAYWRIGHT_RESOLUTION", raising=False)
    monkeypatch.setattr(rendering, "get_settings", Settings)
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
    launch.assert_awaited_once_with(headless=True, timeout=12500)
    page.set_content.assert_awaited_once_with("<p>hello</p>", timeout=12500)
    page.screenshot.assert_awaited_once_with(type="png", full_page=True, timeout=12500)
    browser.new_page.assert_awaited_once_with(
        viewport={"width": 720, "height": 720}, device_scale_factor=300 / 96
    )
    browser.close.assert_awaited_once()
    await rendering.screenshot_html("<p>hello</p>", timeout=5)
    launch.assert_awaited_with(headless=True, timeout=5000)
    page.set_content.assert_awaited_with("<p>hello</p>", timeout=5000)
    page.screenshot.assert_awaited_with(type="png", full_page=True, timeout=5000)
    monkeypatch.setenv("KIRIBOT_PLAYWRIGHT_WIDTH", "960")
    monkeypatch.setenv("KIRIBOT_PLAYWRIGHT_RESOLUTION", "192")
    await rendering.screenshot_html("<p>hello</p>")
    browser.new_page.assert_awaited_with(
        viewport={"width": 960, "height": 720}, device_scale_factor=2
    )
    await rendering.screenshot_html("<p>hello</p>", width=480, resolution=96)
    browser.new_page.assert_awaited_with(
        viewport={"width": 480, "height": 720}, device_scale_factor=1
    )
    await rendering.screenshot_html("<p>hello</p>", width=600)
    browser.new_page.assert_awaited_with(
        viewport={"width": 600, "height": 720}, device_scale_factor=2
    )
    launch.side_effect = Error("missing shared library")
    with pytest.raises(
        RuntimeError, match="install-deps.*missing shared library"
    ) as error:
        await rendering.screenshot_html("<p>hello</p>")
    assert isinstance(error.value.__cause__, Error)


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [0, -1])
@pytest.mark.parametrize("field", ["width", "resolution"])
async def test_invalid_screenshot_dimensions(
    monkeypatch: pytest.MonkeyPatch, field: str, value: int
) -> None:
    check = AsyncMock()
    monkeypatch.setattr(rendering, "_check_chromium", check)
    with pytest.raises(ValueError, match="必须大于零"):
        if field == "width":
            await rendering.screenshot_html("", width=value)
        else:
            await rendering.screenshot_html("", resolution=value)
    check.assert_not_awaited()
    monkeypatch.setenv(f"KIRIBOT_PLAYWRIGHT_{field.upper()}", str(value))
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [0, -1])
async def test_invalid_screenshot_timeout(
    monkeypatch: pytest.MonkeyPatch, timeout: float
) -> None:
    check = AsyncMock()
    monkeypatch.setattr(rendering, "_check_chromium", check)
    with pytest.raises(ValueError, match="截图超时必须大于零"):
        await rendering.screenshot_html("", timeout=timeout)
    check.assert_not_awaited()
