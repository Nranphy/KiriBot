"""模板服务的共享入口"""

from functools import lru_cache
from pathlib import Path

from kiribot.infra.config import get_settings
from kiribot.services.instances import get_instance_service
from kiribot.services.templates.service import TemplateService


@lru_cache
def get_template_service() -> TemplateService:
    settings = get_settings()
    return TemplateService(
        settings.template_config_path,
        get_instance_service(),
        Path.cwd(),
        settings.log_directory,
    )
