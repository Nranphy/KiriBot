"""HTML 截图与可选的无头浏览器运行环境检查"""

import asyncio
import sys
from pathlib import Path

from loguru import logger
from playwright.async_api import Error, async_playwright

from kiribot.infra.config import get_settings

INSTALL_HINT = "请执行 uv run playwright install chromium --only-shell"


async def _check_chromium() -> None:
    """通过安装预览定位当前版本的 Headless Shell，检查文件而不启动浏览器"""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "playwright",
        "install",
        "--dry-run",
        "chromium",
        "--only-shell",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise RuntimeError(
            f"无法查询 Chromium 安装信息：{stderr.decode(errors='replace').strip()}"
        )
    # 安装预览的第一项是 Headless Shell，后续项可能包含 FFmpeg 等依赖。
    location = next(
        (
            line.split(":", 1)[1].strip()
            for line in stdout.decode().splitlines()
            if line.strip().startswith("Install location:")
        ),
        None,
    )
    if location is None:
        raise RuntimeError("无法识别 Playwright 的 Chromium 安装位置")
    directory = Path(location)
    names = {
        "chrome-headless-shell",
        "chrome-headless-shell.exe",
        "headless_shell",
        "headless_shell.exe",
    }
    if not any(path.is_file() and path.name in names for path in directory.rglob("*")):
        raise RuntimeError(f"Chromium Headless Shell 未安装，{INSTALL_HINT}")


async def screenshot_html(
    html: str,
    *,
    timeout: float | None = None,
    width: int | None = None,
    resolution: int | None = None,
) -> bytes:
    """
    将 HTML 整页渲染为 PNG，宽度单位为 CSS 像素，分辨率单位为 DPI

    未指定宽度或分辨率时读取 Manager 配置。分辨率按 CSS 的 96 DPI
    换算为设备像素倍率，不写入 PNG 的打印 DPI 元数据。
    超时单位为秒，未指定时读取 Manager 的 playwright_timeout 配置。
    缺少浏览器或启动失败时提供安装提示。
    """
    settings = get_settings()
    timeout = settings.playwright_timeout if timeout is None else timeout
    width = settings.playwright_width if width is None else width
    resolution = settings.playwright_resolution if resolution is None else resolution
    if timeout <= 0:
        raise ValueError("截图超时必须大于零")
    if width <= 0:
        raise ValueError('截图宽度必须大于零')
    if resolution <= 0:
        raise ValueError('截图分辨率必须大于零')
    async with asyncio.timeout(timeout):
        await _check_chromium()
        async with async_playwright() as playwright:
            try:
                browser = await playwright.chromium.launch(
                    headless=True, timeout=timeout * 1000
                )
            except Error as exc:
                raise RuntimeError(
                    f"Chromium 启动失败，{INSTALL_HINT}；"
                    "Linux 缺少系统依赖时可执行 uv run playwright install-deps chromium。"
                    f"原始错误：{exc}"
                ) from exc
            try:
                page = await browser.new_page(
                    viewport={'width': width, 'height': 720},
                    device_scale_factor=resolution / 96,
                )
                await page.set_content(html, timeout=timeout * 1000)
                return await page.screenshot(type='png', full_page=True, timeout=timeout * 1000)
            finally:
                await browser.close()


async def check_playwright() -> None:
    """检查可选浏览器文件，检查失败只记录警告，允许 Manager 继续启动"""
    settings = get_settings()
    try:
        async with asyncio.timeout(settings.playwright_timeout):
            await _check_chromium()
    except (RuntimeError, TimeoutError, OSError) as exc:
        logger.warning(
            "浏览器环境检查未通过，HTML 渲染暂不可用：{}。{}", exc, INSTALL_HINT
        )
