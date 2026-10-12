# lava-submitter

Submit jobs to a LAVA server through its XML-RPC API.

## Dependency installation

```bash

apt install python3-yaml python3-jinja2 mtools

```

## Configure authentication

```bash
export LAVA_SERVER_URL=https://lava.example.com
export LAVA_USERNAME=api-user
export LAVA_TOKEN=api-token
```

`LAVA_SERVER_URL` may also include `/RPC2`; the client adds that path when needed.

## Submit a job

The CLI uses the bundled template at `src/templates/template.jinja2`. EFIESP is the
default input method:

```bash
PYTHONPATH=src python3 -m cli \
  --efiesp /path/to/efiesp.bin \
  --device-type glymur-crd \
  --job-name custom-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait'
```

EFIESP contents are extracted with mtools and renamed to the template inputs: `Image.gz`, the mapped DTB filename, and `qclinux_ramfs.cpio.gz`. The image data is copied without unpacking.

The direct-file workflow remains available with `--input-method direct`:

```bash
PYTHONPATH=src python3 -m cli --input-method direct \
  --image https://example.com/Image.gz \
  --device-type glymur-crd \
  --ramdisk https://example.com/rootfs.cpio.gz \
  --job-name custom-job
```

Use `--render` to print the rendered YAML instead of submitting it.

## Web form

A small standard-library HTTP server serves a plain HTML form. It uses the same
`JobParameters` dataclass as the CLI and returns rendered YAML:

```bash
PYTHONPATH=src python3 -m web --port 8080
```

Open `http://127.0.0.1:8080/` in a browser. Check **Render only** to preview the YAML;
otherwise the backend submits the rendered job to LAVA.

## TODO

- simplify script execution

