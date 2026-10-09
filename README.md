# lava-submitter

Submit jobs to a LAVA server through its XML-RPC API.

## Dependency installation

```bash

apt install python3-yaml

```

## Configure authentication

```bash
export LAVA_SERVER_URL=https://lava.example.com
export LAVA_USERNAME=api-user
export LAVA_TOKEN=api-token
```

`LAVA_SERVER_URL` may also include `/RPC2`; the client adds that path when needed.

## Submit a job

Create a yaml file containing a job template and pass it over to the submitter.

```bash
PYTHONPATH=src python3 -m cli job.yaml
```

## TODO

- simplify script execution
- add more arguments to the cli
- add base template
- make the template able to be changeable from external arguments
