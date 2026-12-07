"""仅根据进程环境变量检查本机 HTTP 服务，不依赖应用包或 .env 文件"""

import os
from urllib.request import ProxyHandler, build_opener


def main() -> None:
    """按实际监听地址与端口访问公开健康接口，失败时退出非零状态"""
    host = os.environ.get('KIRIBOT_HOST', '127.0.0.1')
    port = os.environ.get('KIRIBOT_PORT', '8000')
    if host == '0.0.0.0':
        host = '127.0.0.1'
    elif host == '::':
        host = '::1'
    if ':' in host:
        host = f'[{host}]'
    with build_opener(ProxyHandler({})).open(f'http://{host}:{port}/api/health', timeout=3) as response:
        if response.status != 200:
            raise RuntimeError(f'健康检查失败：HTTP {response.status}')


if __name__ == '__main__':
    main()
