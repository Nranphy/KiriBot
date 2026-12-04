"""安装当前 Instance 锁文件指定的依赖，可重复执行"""

import subprocess
from pathlib import Path

if __name__ == '__main__':
    subprocess.run(
        ['uv', 'sync', '--locked'],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
