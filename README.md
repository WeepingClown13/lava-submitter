# lava-submitter

Submit jobs to a LAVA server through its XML-RPC API.

## Dependency installation

```bash

apt install python3-yaml python3-jinja2

```

## Configure authentication

```bash
export LAVA_SERVER_URL=https://lava.example.com
export LAVA_USERNAME=api-user
export LAVA_TOKEN=api-token
```

`LAVA_SERVER_URL` may also include `/RPC2`; the client adds that path when needed.

## Submit a job

The CLI uses the bundled template at `src/templates/template.jinja2`.

```bash
PYTHONPATH=src python3 -m cli \
  --image https://example.com/Image.gz \
  --device-type glymur-crd \
  --job-name custom-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait' \
  --ramdisk https://example.com/rootfs.cpio.gz

```

## Render a template

The template variables are explicit CLI arguments. The device type selects the DTB
DTB filename from the backend device-to-DTB map; its URL is derived from the image path. Supported device types are
`glymur-crd`, `mahua-crd`, `purwa-crd`, and `hamoa-crd`.

```bash
PYTHONPATH=src python3 -m cli --render \
  --image https://example.com/Image.gz \
  --device-type glymur-crd \
  --job-name my-kselftest-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait' \
  --ramdisk https://example.com/rootfs.cpio.gz
```

Use `--render` to inspect the generated YAML. Without it, the rendered mapping is
submitted to LAVA.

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

