#!/usr/bin/env python3
"""Apply project rules using sudo, or an ephemeral NET_ADMIN Docker helper."""
import json
import os
import shutil
import tempfile
from pathlib import Path
import subprocess
ROOT = Path(__file__).resolve().parents[2]
compose = [str(ROOT / "deploy/bin/compose.sh")]
ids = subprocess.check_output([*compose, "ps", "-q", "nginx", "minio"], cwd=ROOT, text=True).split()
if len(ids) != 2:
    raise SystemExit("Start Nginx and MinIO before installing ingress rules.")
containers = json.loads(subprocess.check_output(["docker", "inspect", *ids], text=True))
# Persist only networking fields, never Docker's complete configuration/environment.
safe = [{"service": x["Config"]["Labels"]["com.docker.compose.service"],
         "addresses": [n["IPAddress"] for n in x["NetworkSettings"]["Networks"].values() if n["IPAddress"]]} for x in containers]
path = ROOT / "deploy/generated/firewall-containers.json"
path.write_text(json.dumps(safe))
os.chmod(path, 0o600)
script = str(ROOT / "deploy/bin/project-firewall.py")
if os.geteuid() == 0:
    subprocess.run(["python3", script], check=True)
elif shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0:
    subprocess.run(["sudo", "-n", "python3", script], check=True)
else:
    # This minimal helper alone has NET_ADMIN. Application containers do not.
    image = next(x["Config"]["Image"] for x in containers if x["Config"]["Labels"]["com.docker.compose.service"] == "nginx")
    network_path = ROOT / "deploy/generated/network.json"
    with tempfile.TemporaryDirectory(prefix="milk-firewall-") as temporary:
        temporary_path = Path(temporary)
        helper_network = temporary_path / "network.json"
        helper_containers = temporary_path / "firewall-containers.json"
        helper_network.write_bytes(network_path.read_bytes())
        helper_containers.write_bytes(path.read_bytes())
        os.chmod(helper_network, 0o444)
        os.chmod(helper_containers, 0o444)
        subprocess.run([
            "docker", "run", "--rm", "--read-only", "--network", "host",
            "--cap-drop", "ALL", "--cap-add", "NET_ADMIN",
            "--user", "0:0",
            "--security-opt", "no-new-privileges",
            "--mount", f"type=bind,src={helper_network},dst=/run/network.json,readonly",
            "--mount", f"type=bind,src={helper_containers},dst=/run/firewall-containers.json,readonly",
            "--entrypoint", "/usr/local/bin/project-firewall", image,
            "-network", "/run/network.json", "-containers", "/run/firewall-containers.json",
        ], check=True)
