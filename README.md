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
  --dtb https://example.com/device.dtb \
  --job-name custom-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait' \
  --ramdisk https://example.com/rootfs.cpio.gz

```

## Render a template

The template variables are explicit CLI arguments and map directly to Jinja2
variables in the bundled template:

```bash
PYTHONPATH=src python3 -m cli --render \
  --image https://example.com/Image.gz \
  --dtb https://example.com/device.dtb \
  --job-name my-kselftest-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait' \
  --ramdisk https://example.com/rootfs.cpio.gz
```

Use `--render` to inspect the generated YAML. Without it, the rendered mapping is
submitted to LAVA.

## TODO

- simplify script execution

