---
skill: docker
title: "Running Docker in production"
tier: 3
---
Multi-stage builds compile in one stage and copy only the finished artefacts into a small final image. Smaller images start faster and have a smaller attack surface. Containers should run as a non-root user to limit the damage of a compromise. Secrets must not be baked into images, because anyone who can pull the image can read its layers. Memory and CPU limits stop one container from starving the others on the same host. A health check lets the platform detect and replace a container that is running but not working. Pinning base images by digest makes builds reproducible.
