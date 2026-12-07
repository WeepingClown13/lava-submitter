"""Jinja2 rendering for LAVA job templates."""

from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError as JinjaTemplateError


class TemplateError(ValueError):
    """Raised when a LAVA template cannot be rendered or parsed."""


def render_template(
    template_path: str | Path,
    *,
    image: str,
    dtb: str,
    dtb_name: str,
    device_type: str,
    job_name: str,
    cmdline: str,
    ramdisk: str,
    ramdisk_name: str,
    add_tests: bool,
    ignore_timeouts: bool = False,
    test_command: str,
    test_commands: list[str],
    dispatcher_command: str,
    image_name: str = "Image",
    image_is_gzipped: bool = False,
    visibility: str | list = 'public',
) -> tuple[str, dict[str, Any]]:
    """Render a Jinja2 template and return both YAML text and its mapping."""
    path = Path(template_path)
    try:
        environment = Environment(
            loader=FileSystemLoader(str(path.parent)),
            undefined=StrictUndefined,
            autoescape=False,
            keep_trailing_newline=True,
            trim_blocks=True,
        )
        rendered = environment.get_template(path.name).render(
            image=image,
            dtb=dtb,
            dtb_name=dtb_name,
            device_type=device_type,
            job_name=job_name,
            cmdline=cmdline,
            ramdisk=ramdisk,
            ramdisk_name=ramdisk_name,
            add_tests=add_tests,
            ignore_timeouts=ignore_timeouts,
            test_command=test_command,
            test_commands=test_commands,
            dispatcher_command=dispatcher_command,
            image_name=image_name,
            image_is_gzipped=image_is_gzipped,
            visibility=visibility,
        )
    except (OSError, JinjaTemplateError) as exc:
        raise TemplateError(f"could not render template {path}: {exc}") from exc

    try:
        job = yaml.safe_load(rendered)
    except yaml.YAMLError as exc:
        raise TemplateError(f"rendered template is not valid YAML: {exc}") from exc
    if not isinstance(job, dict):
        raise TemplateError("template must contain a YAML mapping")
    return rendered, job
