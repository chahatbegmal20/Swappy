"""Point the already-running API service at a new image.

Does not create a cluster, service, or load balancer, and does not raise
desiredCount. The service keeps its own deployment settings.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

REGION = os.environ.get("AWS_REGION", "ap-southeast-2")
IMAGE = os.environ["IMAGE_URI"]
GROQ_KEY = (os.environ.get("GROQ_API_KEY") or "").strip()

KEEP_TASK_FIELDS = (
    "family",
    "taskRoleArn",
    "executionRoleArn",
    "networkMode",
    "containerDefinitions",
    "volumes",
    "placementConstraints",
    "requiresCompatibilities",
    "cpu",
    "memory",
    "pidMode",
    "ipcMode",
    "proxyConfiguration",
    "inferenceAccelerators",
    "ephemeralStorage",
    "runtimePlatform",
)


def aws(*args: str) -> dict:
    proc = subprocess.run(
        ["aws", *args, "--region", REGION, "--output", "json"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        denied = "AccessDenied" in proc.stderr or "AccessDeniedException" in proc.stderr
        if denied and args[:2] == ("ecs", "list-clusters"):
            print(
                "::error::Image is in ECR. This GitHub user cannot list ECS clusters, "
                "so the running service was left unchanged."
            )
            raise SystemExit(1)
        raise SystemExit(proc.returncode)
    if not proc.stdout.strip():
        return {}
    return json.loads(proc.stdout)


def main() -> None:
    if GROQ_KEY:
        print("::add-mask::" + GROQ_KEY)
    clusters = aws("ecs", "list-clusters").get("clusterArns") or []
    updated = 0
    for cluster in clusters:
        service_arns = aws("ecs", "list-services", "--cluster", cluster).get("serviceArns") or []
        if not service_arns:
            continue
        described = aws(
            "ecs",
            "describe-services",
            "--cluster",
            cluster,
            "--services",
            *service_arns,
        )
        for service in described.get("services") or []:
            if service.get("status") != "ACTIVE":
                continue
            desired = int(service.get("desiredCount") or 0)
            if desired < 1:
                print(f"skip {service.get('serviceName')} desired={desired}")
                continue
            # ECS Express services only report the task definition on their deployments.
            task_arn = service.get("taskDefinition") or service["deployments"][0]["taskDefinition"]
            task = aws("ecs", "describe-task-definition", "--task-definition", task_arn)[
                "taskDefinition"
            ]
            containers = task.get("containerDefinitions") or []
            matched = False
            for container in containers:
                image = container.get("image") or ""
                if "swappy-api" not in image:
                    continue
                matched = True
                container["image"] = IMAGE
                env = list(container.get("environment") or [])
                secret_names = {item.get("name") for item in (container.get("secrets") or [])}
                if GROQ_KEY and "GROQ_API_KEY" not in secret_names:
                    env = [item for item in env if item.get("name") != "GROQ_API_KEY"]
                    env.append({"name": "GROQ_API_KEY", "value": GROQ_KEY})
                container["environment"] = env
            if not matched:
                continue
            payload = {key: task[key] for key in KEEP_TASK_FIELDS if task.get(key) not in (None, [], {})}
            payload["containerDefinitions"] = containers
            path = "/tmp/swappy-task.json"
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            registered = aws("ecs", "register-task-definition", "--cli-input-json", f"file://{path}")
            new_arn = registered["taskDefinition"]["taskDefinitionArn"]
            os.remove(path)
            aws(
                "ecs",
                "update-service",
                "--cluster",
                cluster,
                "--service",
                service["serviceName"],
                "--task-definition",
                new_arn,
                "--desired-count",
                str(desired),
            )
            print(
                f"rolled {service['serviceName']} desired={desired} image={IMAGE.split('/')[-1]}"
            )
            updated += 1
    if updated == 0:
        raise SystemExit("No running swappy-api service found. Nothing new was created.")
    print(f"updated {updated} service(s)")


if __name__ == "__main__":
    main()
