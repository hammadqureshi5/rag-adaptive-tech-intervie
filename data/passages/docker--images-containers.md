---
skill: docker
title: "Images, containers and layers"
tier: 1
---
A Docker image is a read-only template, and a container is a running instance of an image with its own writable layer. Each instruction in a Dockerfile that changes the filesystem creates a layer, and unchanged layers are reused from the build cache. Copying the dependency manifest and installing packages before copying the source code keeps the cache valid when only the code changes. Data written inside a container is lost when the container is removed, so persistent data belongs in a volume. Containers share the host kernel, which makes them lighter than virtual machines. Publishing a port maps a port on the host to a port in the container.
