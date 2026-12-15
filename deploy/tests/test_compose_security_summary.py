import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "bin/compose-security-summary.py"
spec = importlib.util.spec_from_file_location("compose_security_summary", SCRIPT)
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)


def portainer_container(project=None, host_ip="0.0.0.0"):
    labels = {}
    if project:
        labels["com.docker.compose.project"] = project
    return {
        "name": "/portainer",
        "image": "portainer/portainer-ce:2.45.4",
        "user": "",
        "host": {"ReadonlyRootfs": False, "CapDrop": [], "SecurityOpt": []},
        "labels": labels,
        "mounts": [{"Destination": "/var/run/docker.sock", "RW": True}],
        "ports": {"9443/tcp": [{"HostIp": host_ip, "HostPort": "9443"}]},
    }


class ExternalContainerSecurityTests(unittest.TestCase):
    def test_portainer_exposure_is_reported(self):
        issues = summary.external_container_issues(portainer_container(), "milk_schedule")
        self.assertTrue(any("Docker socket" in issue for issue in issues))
        self.assertTrue(any("runs as root" in issue for issue in issues))
        self.assertTrue(any("writable root filesystem" in issue for issue in issues))
        self.assertTrue(any("all interfaces" in issue for issue in issues))

    def test_compose_managed_container_docker_socket_is_still_flagged(self):
        issues = summary.external_container_issues(
            portainer_container(project="milk_schedule"), "milk_schedule"
        )
        self.assertEqual(issues, ["portainer: read-write Docker socket mount is present"])

    def test_loopback_management_port_is_not_marked_public(self):
        issues = summary.external_container_issues(portainer_container(host_ip="127.0.0.1"), "milk_schedule")
        self.assertFalse(any("all interfaces" in issue for issue in issues))

    def test_unmanaged_database_port_on_all_interfaces_is_reported(self):
        container = {
            "name": "/redis-debug",
            "image": "redis:7",
            "user": "999:999",
            "host": {},
            "labels": {},
            "mounts": [],
            "ports": {"6379/tcp": [{"HostIp": "0.0.0.0", "HostPort": "6379"}]},
        }
        issues = summary.external_container_issues(container, "milk_schedule")
        self.assertTrue(any("sensitive service port 6379" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
