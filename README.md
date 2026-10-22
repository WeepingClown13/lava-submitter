# lava-submitter

Submit jobs to a LAVA server through its XML-RPC API.

## Dependency installation

```bash

apt install python3-yaml python3-jinja2 mtools openssh-client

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
  --efiesp hostname:/path/to/efiesp.bin \
  --device-type glymur-crd \
  --job-name custom-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait'
```

The EFIESP path must be an accessible SCP path such as `hostname:/path/to/efiesp.bin`. The current system user is used automatically. The backend fetches it with `scp` into a temporary directory, then extracts its contents with mtools and renames them to the template inputs: `Image`, the mapped DTB filename, and `qclinux_ramfs.cpio.gz`. `Image` is the uncompressed kernel image; it is not a gzip archive and is used directly by `mkbootimg`.

The expected `efiesp.bin` VFAT layout is:

```text
efiesp.bin
├── EFI/
│   └── qclinux/
│       ├── Image
│       └── qclinux_ramfs.cpio.gz
└── dtb/
    └── default-dtcfg.dtb
```

The DTB is copied to the device-specific mapped name, for example
`glymur-crd.dtb`, `x1e80100-crd.dtb`, or `x1p42100-crd.dtb`.

The direct-file workflow remains available with `--input-method direct`:

```bash
PYTHONPATH=src python3 -m cli --input-method direct \
  --image https://example.com/Image \
  --device-type glymur-crd \
  --ramdisk https://example.com/rootfs.cpio.gz \
  --job-name custom-job
```

The `kernelci` workflow uses the latest passing arm64 `gcc-14`
`defconfig+arm64-chromebook+kselftest` build
for the linux-next tree, discovered through the installed `kci-dev` library.
The submitter resolves the `Image` and device DTB URLs and gives those URLs,
along with the fixed ramdisk URL, directly to LAVA. The fixed ramdisk is
`https://storage.kernelci.org/images/rootfs/debian/trixie/20260922.0/arm64/rootfs.cpio.gz`.

Select **KernelCI linux-next** in the web form after configuring `kci-dev` and
the normal LAVA settings. The submitter performs the URL lookup when the job is
rendered or submitted; LAVA downloads the artifacts itself.

Use `--render` to print the rendered YAML instead of submitting it.

When using the form, select **Add tests** to reveal the test command field. The
field accepts multiple lines; each non-empty line becomes a separate inline test step. The command is
added as a simple inline LAVA test action after boot. If **Add tests**
is not selected, no custom test action is included.

Select **Run dispatcher command after tests** to add a LAVA `command` action after
the test action. Enter the command name expected by the LAVA device configuration.
The submitter passes this name through unchanged; the LAVA dispatcher resolves it
and runs it on the dispatcher, not on the target device.

## Web form

A small standard-library HTTP server serves a plain HTML form. It uses the same
`JobParameters` dataclass as the CLI and returns rendered YAML:

```bash
PYTHONPATH=src python3 -m web --host 0.0.0.0 --port 8080 \
  --public-url http://10.190.104.46:8080
```

`--public-url` must be reachable by the LAVA server. EFIESP files are served under
job-specific URLs and removed after LAVA reports a terminal job status. Open
`http://10.190.104.46:8080/` in a browser. Check **Render only** to preview the YAML;
otherwise the backend submits the rendered job to LAVA.

The web form requires the shared token configured through `LAVA_SUBMITTER_TOKEN`.
For the user service, create `~/.config/lava-submitter/environment` with mode `600`:

```text
LAVA_SUBMITTER_TOKEN=replace-with-a-shared-secret
```

Only users who know this token can render or submit jobs through the form.

## User systemd service

The repository includes `systemd/lava-submitter.service`. Update its
`WorkingDirectory`, `PYTHONPATH`, and public hostname if needed. From the repository
root, link it directly for the current user:

```bash
systemctl --user link "$(pwd)/systemd/lava-submitter.service"
systemctl --user daemon-reload
systemctl --user enable --now lava-submitter.service
systemctl --user status lava-submitter.service
```

View logs with:

```bash
journalctl --user -u lava-submitter.service -f
```

## TODO

- simplify script execution

