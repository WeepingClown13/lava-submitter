# LAVA SUBMITTER

Support rendering lava jobs from templates and submitting them to configured lava interface.
It has support for render/submit actions via cli and a web form (hosted locally via python http server).
For job interactions with the lavs instance, it uses the lava XML-RPC API.

Follow the steps below to setup and use the service.

## Dependency installation

```bash
apt install python3-yaml python3-jinja2 mtools openssh-client
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

## Configure authentication

```bash
export LAVA_SERVER_URL=https://lava.example.com
export LAVA_USERNAME=api-user
export LAVA_TOKEN=api-token
export LAVA_SUBMITTER_TOKEN=shared-secret
```

The lava auth token is created from the lava instance. The jobs will be submitted to lava using this token
as the configured user. The LAVA_SUBMITTER_TOKEN is a bit special, it is only required when using the web
hosted interface. This is a simple shared secret string between the user and the service.

The lava submitter frontend can be run with:

```bash
.venv/bin/lava-web --host 0.0.0.0 --port 8080 \
  --public-url http://hostname:8080
```

`--public-url` must be reachable by the LAVA server.

## Submitting a job

The web form has interactive and intuitive fields that can be used to create job definitions via
render only actions and/or to submit them. The web page retains the field contents on render only
actions so that it is easy to check the syntax of the created jobs, but they are cleared on a page
refresh. On a job submission, the job id in lava is returned.

## Workflows

The workflows use the bundled template at `src/templates/template.jinja2` to render various combinations.
The default method used in both web form and cli is EFIESP.

All workflows, except kernelci, fetches the provided input artifacts, extract contents if necessary, and
then serve them on the host via a job specific path on the host temporarily until the job is terminated.
After job submission and on render only actions, the temporary path serving the local artifacts is cleaned
up.

All artifacts are eventually fed to a `mkbootimg` command in the template and the workflow to create a boot
image.

### efiesp

An efiesp.bin is a vfat file bundling certain files like dtb, Image, and ramfs. WP meta uses this internally.
Once an efiesp path is provided, it is fetched using scp, so the format `hostname:/path/to/efiesp.bin` is
expected. if the path is local, the format `localhost:path` can be used. In either cases, the path has to be
accessible for the host for succesfully retrieving the provided file. The efiesp is expected to be structured
in a certain way, containing files in specific locations with predefined filenames.

The expected efiesp.bin layout is:

```text
efiesp.bin
├── EFI/
│   └── qclinux/
│       ├── Image
│       └── qclinux_ramfs.cpio.gz
└── dtb/
    └── default-dtcfg.dtb
```

Once the efiesp is retrieved, the necessary contents are extracted using mcopy, and they are renamed to how
they will be presented in the rendered template. The dtb names are determined from the device-type input and
an internally kept device-type - dtb-name mapping. The kernel image should be an uncompressed kernel image and
not a compressed archive.

Usage:

```bash
.venv/bin/lava-submit efiesp \
  --efiesp hostname:/path/to/efiesp.bin \
  --device-type glymur-crd \
  --job-name custom-job \
  --cmdline 'console=ttyMSM0,115200n8 root=/dev/ram rw rootwait'
```

### direct

Unlike the efiesp workflow which gets a single artifact with everything packed in it, the direct workflow can
be used to provide files one by one. This workflow also uses scp to fetch them. Alternately, a path containing
Image, qclinux_ramfs.cpio.gz, and a dtb corresponding to the device-type given can be used.

Usage:

```bash
.venv/bin/lava-submit direct \
  --direct-path hostname:/artifacts/ \
  --device-type glymur-crd \
  --job-name custom-job
```

To provide each file one by one, use `--image`, `--dtb`, and `--ramdisk` instead of `--direct-path`.

### kernelci

The kernelci workflow uses artifacts from the latest passing arm64 gcc-14 defconfig+arm64-chromebook+kselftest
build for the linux-next tree. The build id and subsequently the dtb and kernel image urls are fetched using
the kernelci api using kci-dev. The urls, which points to files.kernelci.org paths, are then passed over to
the template. The ramfs comes from storage.kernelci.org and the url path is hardcoded to the latest one as they
are not updated frequently. The base is a debian trixie image.

Usage:

```bash
.venv/bin/lava-submit kernelci \
  --device-type glymur-crd \
  --job-name custom-job
```

## Job template rendering

The workflows support only printing the rendered template instead of directly submitting the job. The web form
has a 'render only' button and the cli uses a `--render` flag.

## Running post boot tests

Lava supports running tests on the target after boot. By default the submitter only create boot tests, but post
boost commands to run can be supplied. From the frontend, this is done by clicking the 'Add tests' button and
typing commands in the test area. Each non empty line is added as a member to the yaml list which will be the
template to trigger the tests, meaning it will run every line from the textarea in order as seperate commands.
The cli uses a combination of `--add-tests` and `--test-command` flags for this same purpose. The test command
flag takes a single stirng, but multiple commands can be passed to it using `\n` as the seperator.


## Running commands on the dispatcher

Unlike the post boot tests that run on the target, the dispatcher commands run on the host the target has a
connection with. This is useful if the taget has to be controlled externally, eg. power cycling. The job
template has support for this, but the dispatcher commands to run has to be predefined in the device dictionary
and deployed to the lava sever.

An example of adding commands to device dictionary is:
```jinja2
{% set user_commands = {'set_boot_to_qspi': {'do': 'webrelay --relay 1 on',
                                             'undo': 'webrelay --relay 1 off'} %}
```

Similar to adding post boot tests, the frontend has a button to add dispatcher commands as well. At the moment
only a single command can be given. This field takes the name, or the dictionary key, as defined in the device
dictionary. The equivalent commandline option is `--dispatcher-command`.

Currently the dispatcher commands are run only after post boost tests are run.

## Job visibility

By default, subitted jobs are visible to anyone, with a visibility of `public`. This can be controlled using the
environment variable `LAVA_JOB_VISIBILITY`. The strings `public` and `private` as values to this variable can
respectively set 'public' and 'personal' visibility levels. Any other value is assumed as a group name and the
visibility is set to that group, allowing only the members of the specified group to be able to view the job.
The visibility can be set to multiple groups by providing a comma seperated list of group names. This will be
something like;

```bash
LAVA_JOB_VISIBILITY=group1,group2,group3
```

and this will be rendered in the job definition as;

```jinja2
visibility:
  group:
  - group1
  - group2
  - group3
```

## User systemd service

The repository includes a systemd service unit file at `systemd/lava-submitter.service`. Update its `WorkingDirectory`,
`PYTHONPATH`, and public hostname if needed. After also creating a config file `~/.config/lava-submitter/environment`
with necessary enviroments variables set, it can be used as following:

```bash
systemctl --user link "$(pwd)/systemd/lava-submitter.service"
systemctl --user daemon-reload
systemctl --user enable --now lava-submitter.service
systemctl --user status lava-submitter.service
```

The service logs can be viewed with:

```bash
sudo journalctl _SYSTEMD_USER_UNIT=lava-submitter.service -f
```
