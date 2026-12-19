#!/usr/bin/env python3
"""Print Compose/runtime security metadata without exposing environment values."""
import argparse
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy/bin/compose.sh"
SENSITIVE = re.compile(
    r"(?:PASS(?:WORD)?|SECRET|(?:^|_)TOKEN(?!_TTL)|API[_-]?KEY|PRIVATE[_-]?KEY|"
    r"DATABASE_URL|REDIS_URL|ACCESS_KEY|CREDENTIAL)",
    re.IGNORECASE,
)
EXTERNAL_SENSITIVE_PORTS = {
    "2375", "2376", "3306", "5432", "6379", "8000", "9000", "9200", "9443", "11211", "27017",
}


def run(command):
    """Capture command output in memory and suppress potentially sensitive errors."""
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}); output suppressed")
    return result.stdout


def runtime_containers(service):
    ids = run([str(COMPOSE), "--profile", "operations", "ps", "-q", service]).split()
    if not ids:
        return []
    template = (
        "{{.Name}}\t{{.Config.User}}\t{{.Config.Image}}\t{{.State.Status}}"
        "\t{{.HostConfig.ReadonlyRootfs}}\t{{json .HostConfig.CapDrop}}"
        "\t{{json .HostConfig.CapAdd}}\t{{json .HostConfig.SecurityOpt}}"
        "\t{{.HostConfig.Privileged}}\t{{json .Config.Env}}\t{{json .Mounts}}"
    )
    result = run(["docker", "inspect", "--format", template, *ids])
    return [line.split("\t", 10) for line in result.splitlines() if line]


def has_docker_socket_mount(mounts):
    return any(
        mount.get("Destination") == "/var/run/docker.sock" and mount.get("RW") is True
        for mount in mounts or []
    )


def external_container_issues(container, project_name):
    """Flag host-level Docker control surfaces outside this Compose project."""
    labels = container.get("labels") or {}
    managed = labels.get("com.docker.compose.project") == project_name

    name = container.get("name", "unknown").lstrip("/")
    image = container.get("image", "")
    host = container.get("host") or {}
    mounts = container.get("mounts") or []
    ports = container.get("ports") or {}
    is_portainer = name == "portainer" or image.startswith("portainer/portainer-ce:")
    issues = []
    if has_docker_socket_mount(mounts):
        issues.append(f"{name}: read-write Docker socket mount is present")
    if managed:
        return issues
    if not is_portainer:
        for container_port, bindings in ports.items():
            target = container_port.split("/", 1)[0]
            if target not in EXTERNAL_SENSITIVE_PORTS:
                continue
            for binding in bindings or []:
                host_ip = binding.get("HostIp", "")
                if host_ip in ("", "0.0.0.0", "::", "::0"):
                    issues.append(
                        f"{name}: sensitive service port {binding.get('HostPort', target)} is published on all interfaces"
                    )
        return issues

    user = container.get("user", "")
    if user in ("", "0", "root", "0:0", "root:root"):
        issues.append(f"{name}: external management container runs as root")
    if not host.get("ReadonlyRootfs", False):
        issues.append(f"{name}: external management container has a writable root filesystem")
    if "ALL" not in (host.get("CapDrop") or []):
        issues.append(f"{name}: external management container does not drop all capabilities")
    if "no-new-privileges:true" not in (host.get("SecurityOpt") or []):
        issues.append(f"{name}: external management container lacks no-new-privileges")

    public_management_ports = set()
    for container_port, bindings in ports.items():
        target = container_port.split("/", 1)[0]
        if target not in {"8000", "9000", "9443"}:
            continue
        for binding in bindings or []:
            host_ip = binding.get("HostIp", "")
            if host_ip in ("", "0.0.0.0", "::", "::0"):
                public_management_ports.add(binding.get("HostPort", target))
    for port in sorted(public_management_ports):
        issues.append(f"{name}: management port {port} is published on all interfaces")
    return issues


def external_runtime_containers(project_name):
    ids = run(["docker", "ps", "-q"]).split()
    if not ids:
        return []
    template = (
        "{{.Name}}\t{{.Config.Image}}\t{{.Config.User}}\t"
        "{{.HostConfig.ReadonlyRootfs}}\t{{json .HostConfig.CapDrop}}\t"
        "{{json .HostConfig.SecurityOpt}}\t{{json .Config.Labels}}\t"
        "{{json .Mounts}}\t{{json .NetworkSettings.Ports}}"
    )
    result = run(["docker", "inspect", "--format", template, *ids])
    containers = []
    for line in result.splitlines():
        fields = line.split("\t", 8)
        if len(fields) != 9:
            raise RuntimeError("Docker returned invalid external runtime metadata")
        try:
            container = {
                "name": fields[0],
                "image": fields[1],
                "user": fields[2],
                "host": {
                    "ReadonlyRootfs": fields[3].lower() == "true",
                    "CapDrop": json.loads(fields[4]),
                    "SecurityOpt": json.loads(fields[5]),
                },
                "labels": json.loads(fields[6]),
                "mounts": json.loads(fields[7]),
                "ports": json.loads(fields[8]),
            }
        except json.JSONDecodeError:
            raise RuntimeError("Docker returned invalid external runtime metadata") from None
        managed = (container.get("labels") or {}).get("com.docker.compose.project") == project_name
        if not managed and external_container_issues(container, project_name):
            containers.append(container)
    return containers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-runtime",
        action="store_true",
        help="return nonzero if running containers drift from configured security settings",
    )
    parser.add_argument(
        "--ignore-runtime-service",
        action="append",
        default=[],
        metavar="SERVICE",
        help="exclude one explicitly named Compose service from runtime drift enforcement",
    )
    args = parser.parse_args()
    runtime_issues = []
    try:
        config = json.loads(
            run([str(COMPOSE), "--profile", "operations", "config", "--format", "json"])
        )
        project_name = config.get("name", "")
        services = config.get("services", {})
        ignored_runtime_services = set(args.ignore_runtime_service)
        unknown_ignored_services = ignored_runtime_services - set(services)
        if unknown_ignored_services:
            names = ", ".join(sorted(unknown_ignored_services))
            raise RuntimeError(f"Unknown runtime service exclusion(s): {names}")
        for name, service in sorted(services.items()):
            user = service.get("user") or "image default"
            read_only = bool(service.get("read_only", False))
            privileged = bool(service.get("privileged", False))
            caps_drop = service.get("cap_drop", [])
            caps_add = service.get("cap_add", [])
            no_new_privileges = "no-new-privileges:true" in service.get("security_opt", [])
            sensitive_keys = sorted(
                key for key in (service.get("environment") or {}) if SENSITIVE.search(key)
            )
            ports = []
            for port in service.get("ports", []) or []:
                published = port.get("published")
                host_ip = port.get("host_ip")
                prefix = f"{host_ip}:" if host_ip else ""
                ports.append(f"{prefix}{published}->{port.get('target')}/{port.get('protocol', 'tcp')}")

            print(f"{name}: image={service.get('image', '<build-only>')} user={user}")
            print(
                f"  read_only={read_only} privileged={privileged} "
                f"cap_drop_all={'ALL' in caps_drop} cap_add={','.join(caps_add) or 'none'} "
                f"no_new_privileges={no_new_privileges}"
            )
            print(f"  published_ports={','.join(ports) or 'none'}")
            print(f"  sensitive_environment_keys={','.join(sensitive_keys) or 'none'} (values suppressed)")
            if args.check_runtime and name in ignored_runtime_services:
                print("  runtime_check=excluded by explicit service selection")
            containers = runtime_containers(name)
            if (
                args.check_runtime
                and name not in ignored_runtime_services
                and not containers
                and service.get("restart") != "no"
                and not service.get("profiles")
            ):
                runtime_issues.append(f"{name}: configured long-running service is absent")
            for container in containers:
                (
                    container_name,
                    runtime_user,
                    image,
                    status,
                    runtime_read_only,
                    runtime_cap_drop,
                    runtime_cap_add,
                    runtime_security_options,
                    runtime_privileged,
                    runtime_environment,
                    runtime_mounts,
                ) = container
                container_name = container_name.lstrip("/")
                try:
                    runtime_cap_drop = json.loads(runtime_cap_drop)
                    runtime_cap_add = json.loads(runtime_cap_add)
                    runtime_security_options = json.loads(runtime_security_options)
                    runtime_environment = json.loads(runtime_environment)
                    runtime_mounts = json.loads(runtime_mounts)
                except json.JSONDecodeError:
                    raise RuntimeError("Docker returned invalid runtime security metadata") from None
                runtime_sensitive_keys = {
                    entry.split("=", 1)[0]
                    for entry in (runtime_environment or [])
                    if SENSITIVE.search(entry.split("=", 1)[0])
                }
                extra_sensitive_keys = sorted(runtime_sensitive_keys - set(sensitive_keys))
                runtime_no_new_privileges = "no-new-privileges:true" in (runtime_security_options or [])
                runtime_privileged = runtime_privileged.lower() == "true"
                expected_user = str(service.get("user") or "")
                expected_cap_drop = set(caps_drop or [])
                actual_cap_drop = set(runtime_cap_drop or [])
                expected_cap_add = set(caps_add or [])
                actual_cap_add = set(runtime_cap_add or [])
                if args.check_runtime and name not in ignored_runtime_services:
                    if (
                        status != "running"
                        and service.get("restart") != "no"
                        and not service.get("profiles")
                    ):
                        runtime_issues.append(f"{name}/{container_name}: configured service is not running")
                    if read_only and runtime_read_only.lower() != "true":
                        runtime_issues.append(f"{name}/{container_name}: root filesystem is writable")
                    if not expected_cap_drop.issubset(actual_cap_drop):
                        runtime_issues.append(f"{name}/{container_name}: configured capabilities were not dropped")
                    if actual_cap_add - expected_cap_add:
                        runtime_issues.append(f"{name}/{container_name}: unexpected capabilities were added")
                    if no_new_privileges and not runtime_no_new_privileges:
                        runtime_issues.append(f"{name}/{container_name}: no-new-privileges is missing")
                    if runtime_privileged and not privileged:
                        runtime_issues.append(f"{name}/{container_name}: container is privileged")
                    if expected_user and runtime_user != expected_user:
                        runtime_issues.append(f"{name}/{container_name}: configured user does not match runtime")
                    if extra_sensitive_keys:
                        runtime_issues.append(f"{name}/{container_name}: unexpected sensitive environment keys are present")
                    if has_docker_socket_mount(runtime_mounts):
                        runtime_issues.append(f"{name}/{container_name}: read-write Docker socket mount is present")
                print(
                    f"  runtime={container_name} configured_user={runtime_user or 'image default'} "
                    f"image={image} status={status}"
                )
                print(
                    f"  runtime_read_only={runtime_read_only} "
                    f"cap_drop_all={'ALL' in (runtime_cap_drop or [])} "
                    f"cap_add={','.join(runtime_cap_add or []) or 'none'} "
                    f"no_new_privileges={runtime_no_new_privileges}"
                )
                print(
                    "  runtime_extra_sensitive_environment_keys="
                    f"{','.join(extra_sensitive_keys) or 'none'} (values suppressed)"
                )
        external_containers = external_runtime_containers(project_name)
        for container in external_containers:
            issues = external_container_issues(container, project_name)
            print(
                f"external_management_container={container['name'].lstrip('/')} "
                f"image={container['image']} user={container['user'] or 'image default'}"
            )
            print(f"  external_security_issues={'; '.join(issues)}")
            runtime_issues.extend(issues)
        if args.check_runtime:
            if runtime_issues:
                print("Runtime security check failed:")
                for issue in runtime_issues:
                    print(f"  {issue}")
                return 1
            print("Runtime security check passed.")
        return 0
    except (RuntimeError, json.JSONDecodeError) as error:
        raise SystemExit(f"Security summary failed: {error}") from None


if __name__ == "__main__":
    raise SystemExit(main())
